from datetime import datetime, timezone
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


def headers(client, uid):
    token = client.app.state.token_provider.issue(uid)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def result_users(db_session):
    users = [User(id=uuid4(), login="result_" + uuid4().hex,
                  password_hash="test-only-placeholder") for _ in range(2)]
    db_session.add_all(users)
    db_session.commit()
    return [user.id for user in users]


@pytest.fixture
def result_rates(client):
    provider = Mock(spec=RateProvider)
    provider.get_current.return_value = RatesResponse(
        table_number="test/C/NBP", effective_date=datetime.now(WARSAW).date(),
        rates=[{"currency": "EUR", "bid": "3.90", "ask": "4.00"}],
    )
    client.app.dependency_overrides[get_rate_provider] = lambda: provider
    try:
        yield provider
    finally:
        client.app.dependency_overrides.pop(get_rate_provider, None)


def snapshot(session, uid):
    return (
        set(session.execute(select(WalletBalance.currency, WalletBalance.amount)
                            .where(WalletBalance.user_id == uid)).tuples()),
        set(session.scalars(select(Operation.operation_id).where(Operation.user_id == uid))),
        set(session.scalars(select(Transaction.id).where(Transaction.user_id == uid))),
    )


@pytest.mark.parametrize("kind", ["DEPOSIT", "BUY", "SELL", "REJECTED"])
def test_result_reproduces_original_response_without_financial_changes(
    client, db_session, result_users, result_rates, kind,
):
    uid = result_users[0]
    auth = headers(client, uid)
    oid = uuid4()
    original = client.post("/api/v1/wallet/deposits", headers=auth,
                           json={"operation_id": str(oid), "amount": "100.00"})
    assert original.status_code == 201
    if kind != "DEPOSIT":
        oid = uuid4()
        original = client.post("/api/v1/wallet/exchanges", headers=auth, json={
            "operation_id": str(oid), "source_currency": "PLN",
            "target_currency": "EUR", "source_amount": "120.00" if kind == "REJECTED" else "40.00",
        })
        assert original.status_code == (409 if kind == "REJECTED" else 201)
    if kind == "SELL":
        oid = uuid4()
        original = client.post("/api/v1/wallet/exchanges", headers=auth, json={
            "operation_id": str(oid), "source_currency": "EUR",
            "target_currency": "PLN", "source_amount": "10.00",
        })
        assert original.status_code == 201

    # A later balance change must not change the stored outcome or response.
    assert client.post("/api/v1/wallet/deposits", headers=auth,
                       json={"operation_id": str(uuid4()), "amount": "50.00"}).status_code == 201
    before = snapshot(db_session, uid)
    result_rates.get_current.side_effect = RuntimeError("Result lookup must not call NBP")
    response = client.get(f"/api/v1/operations/{oid}", headers=auth)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert set(body) == {
        "operation_id", "type", "status", "http_status", "response_body",
        "created_at", "completed_at", "error_code",
    }
    assert body["operation_id"] == str(oid)
    assert body["http_status"] == original.status_code
    assert body["response_body"] == original.json()
    assert body["type"] == ("BUY" if kind == "REJECTED" else kind)
    assert body["status"] == ("REJECTED" if kind == "REJECTED" else "SUCCEEDED")
    assert body["error_code"] == ("INSUFFICIENT_FUNDS" if kind == "REJECTED" else None)
    assert datetime.fromisoformat(body["completed_at"]) >= datetime.fromisoformat(body["created_at"])
    assert client.get(f"/api/v1/operations/{oid}", headers=auth).json() == body
    assert snapshot(db_session, uid) == before
    assert not db_session.dirty


def test_foreign_result_is_indistinguishable_from_missing(client, result_users):
    owner, other = result_users
    oid = uuid4()
    assert client.post("/api/v1/wallet/deposits", headers=headers(client, owner),
                       json={"operation_id": str(oid), "amount": "12.34"}).status_code == 201
    foreign = client.get(f"/api/v1/operations/{oid}", headers=headers(client, other))
    missing = client.get(f"/api/v1/operations/{uuid4()}", headers=headers(client, other))
    assert foreign.status_code == missing.status_code == 404
    assert foreign.json() == missing.json()
    assert foreign.json()["detail"]["code"] == "OPERATION_RESULT_NOT_FOUND"
    assert foreign.headers["cache-control"] == missing.headers["cache-control"] == "no-store"


def test_same_operation_id_returns_each_owners_result(client, result_users):
    oid = uuid4()
    for uid, amount in zip(result_users, ["10.00", "20.00"]):
        original = client.post("/api/v1/wallet/deposits", headers=headers(client, uid),
                               json={"operation_id": str(oid), "amount": amount})
        assert original.status_code == 201
    for uid, amount in zip(result_users, ["10.00", "20.00"]):
        response = client.get(f"/api/v1/operations/{oid}", headers=headers(client, uid))
        assert response.status_code == 200
        assert response.json()["response_body"]["amount"] == amount


@pytest.mark.parametrize("auth", [None, "Bearer invalid", "Basic invalid"])
def test_operation_result_requires_authentication(client, auth):
    response = client.get(f"/api/v1/operations/{uuid4()}",
                          headers={} if auth is None else {"Authorization": auth})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_invalid_operation_uuid_is_rejected(client, db_session, result_users):
    before = db_session.scalar(select(func.count()).select_from(Operation))
    response = client.get("/api/v1/operations/not-a-uuid", headers=headers(client, result_users[0]))
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "VALIDATION_ERROR"
    assert db_session.scalar(select(func.count()).select_from(Operation)) == before


def test_operation_result_is_documented_as_protected(client):
    schema = client.get("/openapi.json").json()
    route = schema["paths"]["/api/v1/operations/{operation_id}"]["get"]
    assert route["security"]
    assert {parameter["name"] for parameter in route["parameters"]} == {"operation_id"}


def test_result_is_only_visible_after_commit():
    # Uses real independent connections to check visibility, not a shared SAVEPOINT.
    engine = create_engine(get_settings().database_url, connect_args={"connect_timeout": 5})
    uid, oid = uuid4(), uuid4()
    now = datetime.now(timezone.utc)
    try:
        with Session(engine) as session:
            session.add(User(id=uid, login="visibility_" + uid.hex,
                             password_hash="test-only-placeholder"))
            session.commit()
        application = create_app()
        with Session(engine) as writer, TestClient(application) as client:
            auth = headers(client, uid)
            writer.add(Operation(
                user_id=uid, operation_id=oid, request_fingerprint="a" * 64,
                type="BUY", status="REJECTED", http_status=409,
                response_body={"detail": {"code": "INSUFFICIENT_FUNDS"}},
                error_code="INSUFFICIENT_FUNDS", created_at=now, completed_at=now,
            ))
            writer.flush()
            response = client.get(f"/api/v1/operations/{oid}", headers=auth)
            assert response.status_code == 404
            assert response.headers["cache-control"] == "no-store"
            writer.commit()
            response = client.get(f"/api/v1/operations/{oid}", headers=auth)
            assert response.status_code == 200
            assert response.json()["status"] == "REJECTED"
            assert response.json()["http_status"] == 409
    finally:
        try:
            with Session(engine) as session:
                session.execute(delete(Operation).where(Operation.user_id == uid))
                session.execute(delete(User).where(User.id == uid))
                session.commit()
        finally:
            engine.dispose()
