from datetime import datetime
from decimal import Decimal
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_rate_provider
from app.core.config import get_settings
from app.integrations.nbp import RateProvider
from app.main import create_app
from app.models import Operation, Transaction, User, WalletBalance
from app.schemas.rates import RatesResponse
from app.services.rates import WARSAW


@pytest.fixture
def restart_user():
    engine = create_engine(
        get_settings().database_url, connect_args={"connect_timeout": 5},
    )
    uid = uuid4()
    try:
        with Session(engine) as session:
            session.add(User(id=uid, login="restart_" + uid.hex,
                             password_hash="test-only-placeholder"))
            session.flush()
            session.add_all([
                WalletBalance(user_id=uid, currency="PLN", amount=Decimal("100.00")),
                WalletBalance(user_id=uid, currency="EUR", amount=Decimal("25.00")),
            ])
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


def snapshot(engine, uid):
    with Session(engine) as session:
        balances = dict(session.execute(
            select(WalletBalance.currency, WalletBalance.amount)
            .where(WalletBalance.user_id == uid)
        ).tuples().all())
        operations = session.scalar(select(func.count()).select_from(Operation)
                                    .where(Operation.user_id == uid))
        transactions = session.scalar(select(func.count()).select_from(Transaction)
                                      .where(Transaction.user_id == uid))
        return balances, operations, transactions


@pytest.mark.parametrize("kind,expected_pln,expected_eur", [
    ("DEPOSIT", "110.00", "25.00"),
    ("BUY", "60.00", "35.00"),
    ("SELL", "139.00", "15.00"),
    ("REJECTED", "100.00", "25.00"),
])
def test_result_and_duplicate_protection_survive_application_recreation(
    restart_user, kind, expected_pln, expected_eur,
):
    # This checks application lifecycle recreation with fresh connections/providers,
    # not a process crash or a PostgreSQL restart.
    engine, uid = restart_user
    oid = uuid4()
    path = "/api/v1/wallet/deposits" if kind == "DEPOSIT" else "/api/v1/wallet/exchanges"
    payload = {"operation_id": str(oid)}
    if kind == "DEPOSIT":
        payload["amount"] = "10.00"
    else:
        payload.update(
            source_currency="EUR" if kind == "SELL" else "PLN",
            target_currency="PLN" if kind == "SELL" else "EUR",
            source_amount="10.00" if kind == "SELL" else ("120.00" if kind == "REJECTED" else "40.00"),
        )
    rates = Mock(spec=RateProvider)
    rates.get_current.return_value = RatesResponse(
        table_number="test/C/NBP", effective_date=datetime.now(WARSAW).date(),
        rates=[{"currency": "EUR", "bid": "3.90", "ask": "4.00"}],
    )
    first_app = create_app()
    first_app.dependency_overrides[get_rate_provider] = lambda: rates
    try:
        with TestClient(first_app) as first_client:
            token = first_app.state.token_provider.issue(uid)
            auth = {"Authorization": f"Bearer {token}"}
            original = first_client.post(path, headers=auth, json=payload)
            assert original.status_code == (409 if kind == "REJECTED" else 201)
            before_restart = first_client.get(f"/api/v1/operations/{oid}", headers=auth)
            assert before_restart.status_code == 200
            old_database = first_app.state.database
    finally:
        first_app.dependency_overrides.clear()

    expected = (
        {"PLN": Decimal(expected_pln), "EUR": Decimal(expected_eur)},
        1, 0 if kind == "REJECTED" else 1,
    )
    assert snapshot(engine, uid) == expected
    unavailable_rates = Mock(spec=RateProvider)
    unavailable_rates.get_current.side_effect = RuntimeError("Stored result must not need NBP")
    second_app = create_app()
    second_app.dependency_overrides[get_rate_provider] = lambda: unavailable_rates
    try:
        with TestClient(second_app) as second_client:
            assert second_app.state.database is not old_database
            # With unchanged signing settings, the original token remains valid.
            recovered = second_client.get(f"/api/v1/operations/{oid}", headers=auth)
            assert recovered.status_code == 200
            assert recovered.json() == before_restart.json()
            assert recovered.json()["response_body"] == original.json()
            repeated = second_client.post(path, headers=auth, json=payload)
            assert repeated.status_code == original.status_code
            assert repeated.json() == original.json()

            amount_field = "amount" if kind == "DEPOSIT" else "source_amount"
            changed = {**payload, amount_field: str(Decimal(payload[amount_field]) + Decimal("1.00"))}
            conflict = second_client.post(path, headers=auth, json=changed)
            assert conflict.status_code == 409
            assert conflict.json()["detail"]["code"] == "OPERATION_CONFLICT"
            wallet = second_client.get("/api/v1/wallet", headers=auth)
            assert wallet.status_code == 200
            assert {item["currency"]: Decimal(item["amount"])
                    for item in wallet.json()["balances"]} == expected[0]
            unavailable_rates.get_current.assert_not_called()
            assert snapshot(engine, uid) == expected
    finally:
        second_app.dependency_overrides.clear()
