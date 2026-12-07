from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, delete, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.models import Operation, Transaction, User, WalletBalance
from app.schemas.deposit import DepositRequest
from app.services.deposit import DepositService, MAX_BALANCE


@pytest.fixture
def deposit_user(db_session: Session) -> User:
    user = User(
        id=uuid4(), login="deposit_" + uuid4().hex,
        password_hash="test-only-placeholder",
    )
    db_session.add(user)
    db_session.commit()
    return user


def headers(client: TestClient, user_id: UUID) -> dict[str, str]:
    token = client.app.state.token_provider.issue(user_id)
    return {"Authorization": f"Bearer {token}"}


def post_deposit(client, user_id, operation_id, amount):
    return client.post(
        "/api/v1/wallet/deposits",
        headers=headers(client, user_id),
        json={"operation_id": str(operation_id), "amount": amount},
    )


def count(session, model, user_id):
    return session.scalar(
        select(func.count()).select_from(model).where(model.user_id == user_id)
    )


def test_deposit_replay_and_conflict(client, db_session, deposit_user):
    uid = deposit_user.id
    oid = uuid4()
    first = post_deposit(client, uid, oid, "10.00")
    assert first.status_code == 201
    assert first.json()["amount"] == "10.00"
    assert first.json()["currency"] == "PLN"
    assert first.json()["operation_id"] == str(oid)
    assert post_deposit(client, uid, oid, "10").json() == first.json()
    assert post_deposit(client, uid, uuid4(), "2.34").status_code == 201
    replay = post_deposit(client, uid, oid, "10.0")
    assert replay.status_code == 201 and replay.json() == first.json()
    conflict = post_deposit(client, uid, oid, "11.00")
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "OPERATION_CONFLICT"
    wallet = client.get("/api/v1/wallet", headers=headers(client, uid))
    assert wallet.json() == {"balances": [{"currency": "PLN", "amount": "12.34"}]}
    assert count(db_session, Operation, uid) == count(db_session, Transaction, uid) == 2
    tx = db_session.get(Transaction, UUID(first.json()["transaction_id"]))
    assert tx.user_id == uid and tx.target_amount == Decimal("10.00")


@pytest.mark.parametrize("amount", ["0", "-1", "1.001", "NaN", "Infinity", "1000000000000000000.00"])
def test_invalid_amount_has_no_effect(client, db_session, deposit_user, amount):
    response = post_deposit(client, deposit_user.id, uuid4(), amount)
    assert response.status_code == 422
    for model in (WalletBalance, Operation, Transaction):
        assert count(db_session, model, deposit_user.id) == 0


@pytest.mark.parametrize("auth", [None, "Bearer invalid"])
def test_deposit_requires_authentication(client, db_session, auth):
    before = db_session.scalar(select(func.count()).select_from(Operation))
    response = client.post(
        "/api/v1/wallet/deposits",
        headers={} if auth is None else {"Authorization": auth},
        json={"operation_id": str(uuid4()), "amount": "1.00"},
    )
    assert response.status_code == 401
    assert db_session.scalar(select(func.count()).select_from(Operation)) == before


def test_deposit_id_is_scoped_to_owner(client, db_session, deposit_user):
    other = User(id=uuid4(), login="other_" + uuid4().hex, password_hash="test-only-placeholder")
    db_session.add(other)
    db_session.commit()
    oid = uuid4()
    assert post_deposit(client, deposit_user.id, oid, "1.00").status_code == 201
    assert post_deposit(client, other.id, oid, "2.00").status_code == 201
    assert db_session.get(WalletBalance, (deposit_user.id, "PLN")).amount == Decimal("1.00")
    assert db_session.get(WalletBalance, (other.id, "PLN")).amount == Decimal("2.00")


def test_overflow_rejection_is_persisted(client, db_session, deposit_user):
    uid = deposit_user.id
    db_session.add(WalletBalance(user_id=uid, currency="PLN", amount=MAX_BALANCE))
    db_session.commit()
    oid = uuid4()
    rejected = post_deposit(client, uid, oid, "0.01")
    assert rejected.status_code == 409
    assert rejected.json()["detail"]["code"] == "BALANCE_LIMIT_EXCEEDED"
    assert db_session.get(WalletBalance, (uid, "PLN")).amount == MAX_BALANCE
    assert count(db_session, Transaction, uid) == 0
    assert db_session.get(Operation, (uid, oid)).status == "REJECTED"
    db_session.get(WalletBalance, (uid, "PLN")).amount = Decimal("0.00")
    db_session.commit()
    replay = post_deposit(client, uid, oid, "0.01")
    assert replay.status_code == 409 and replay.json() == rejected.json()
    assert db_session.get(WalletBalance, (uid, "PLN")).amount == Decimal("0.00")


def test_history_failure_rolls_back_everything(db_session, deposit_user, monkeypatch):
    uid = deposit_user.id
    oid = uuid4()
    uow = SqlAlchemyUnitOfWork(db_session)

    def fail(_):
        raise RuntimeError("Simulated history failure")

    monkeypatch.setattr(uow.transactions, "add", fail)
    with pytest.raises(RuntimeError, match="Simulated history failure"):
        DepositService(uow).deposit(uid, DepositRequest(operation_id=oid, amount="1.00"))
    assert db_session.get(Operation, (uid, oid)) is None
    assert db_session.get(WalletBalance, (uid, "PLN")) is None
    assert count(db_session, Transaction, uid) == 0


@pytest.fixture
def committed_deposit_user() -> Iterator[tuple[Engine, UUID]]:
    # Independent connections require a committed user; clean up only this UUID.
    engine = create_engine(get_settings().database_url, connect_args={"connect_timeout": 5})
    uid = uuid4()
    try:
        with Session(engine) as session:
            session.add(User(id=uid, login="parallel_" + uid.hex, password_hash="test-only-placeholder"))
            session.commit()
        yield engine, uid
    finally:
        try:
            with Session(engine) as session:
                for model in (Transaction, Operation, WalletBalance):
                    session.execute(delete(model).where(model.user_id == uid))
                session.execute(delete(User).where(User.id == uid))
                session.commit()
        finally:
            engine.dispose()


@pytest.mark.parametrize("duplicate", [True, False])
def test_concurrent_deposits(committed_deposit_user, duplicate):
    engine, uid = committed_deposit_user
    barrier = Barrier(2)
    common_id = uuid4()

    def run(_):
        oid = common_id if duplicate else uuid4()
        with Session(engine) as session:
            session.execute(select(func.set_config("lock_timeout", "5s", True)))
            barrier.wait(timeout=5)
            return DepositService(SqlAlchemyUnitOfWork(session)).deposit(
                uid, DepositRequest(operation_id=oid, amount="10.00")
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, range(2)))
    assert all(result.http_status == 201 for result in results)
    if duplicate:
        assert results[0] == results[1]
    expected_count = 1 if duplicate else 2
    with Session(engine) as session:
        assert session.get(WalletBalance, (uid, "PLN")).amount == Decimal("10.00") * expected_count
        assert count(session, Operation, uid) == count(session, Transaction, uid) == expected_count
