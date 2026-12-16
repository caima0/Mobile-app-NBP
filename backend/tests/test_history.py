from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.api.dependencies import get_rate_provider
from app.integrations.nbp import RateProvider
from app.models import Operation, Transaction, User
from app.schemas.rates import RatesResponse
from app.services.rates import WARSAW


def headers(client, uid):
    token = client.app.state.token_provider.issue(uid)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def history_data(db_session):
    users = [User(id=uuid4(), login="history_" + uuid4().hex,
                  password_hash="test-only-placeholder") for _ in range(3)]
    db_session.add_all(users)
    db_session.flush()
    start = datetime(2026, 1, 2, 12, tzinfo=timezone.utc)
    own = []
    for index, kind in enumerate(["DEPOSIT", "BUY", "SELL", "DEPOSIT", "BUY"]):
        uid = users[0].id
        oid, tid = uuid4(), uuid4()
        # Two identical timestamps exercise the UUID tie-breaker.
        timestamp = start + timedelta(seconds=index // 2)
        db_session.add(Operation(
            user_id=uid, operation_id=oid, request_fingerprint="a" * 64,
            type=kind, status="SUCCEEDED", http_status=201, response_body={},
            created_at=timestamp, completed_at=timestamp,
        ))
        db_session.flush()
        movement = {}
        if kind != "DEPOSIT":
            movement = dict(
                source_currency="PLN" if kind == "BUY" else "EUR",
                source_amount=Decimal("40.00") if kind == "BUY" else Decimal("10.00"),
                applied_rate=Decimal("4.00"), rate_date=timestamp.date(),
            )
        transaction = Transaction(
            id=tid, user_id=uid, operation_id=oid,
            target_currency="EUR" if kind == "BUY" else "PLN",
            target_amount=Decimal("10.00") if kind == "BUY" else Decimal("40.00"),
            executed_at=timestamp, **movement,
        )
        db_session.add(transaction)
        own.append(transaction)
    # Same operation ID under another owner must not duplicate or contaminate results.
    timestamp = start + timedelta(days=1)
    db_session.add(Operation(
        user_id=users[1].id, operation_id=own[0].operation_id,
        request_fingerprint="b" * 64, type="DEPOSIT", status="SUCCEEDED",
        http_status=201, response_body={}, created_at=timestamp, completed_at=timestamp,
    ))
    db_session.flush()
    db_session.add(Transaction(
        user_id=users[1].id, operation_id=own[0].operation_id,
        target_currency="PLN", target_amount=Decimal("999.00"), executed_at=timestamp,
    ))
    db_session.add(Operation(
        user_id=users[0].id, operation_id=uuid4(), request_fingerprint="c" * 64,
        type="BUY", status="REJECTED", http_status=409,
        response_body={"detail": {"code": "INSUFFICIENT_FUNDS"}},
        error_code="INSUFFICIENT_FUNDS", created_at=timestamp, completed_at=timestamp,
    ))
    db_session.commit()
    ordered = sorted(own, key=lambda tx: (tx.executed_at, tx.id.int), reverse=True)
    return [u.id for u in users], ordered


def test_history_contains_only_own_successful_movements(client, db_session, history_data):
    users, ordered = history_data
    before = db_session.scalar(select(func.count()).select_from(Transaction))
    response = client.get("/api/v1/wallet/history", headers=headers(client, users[0]))
    assert response.status_code == 200
    body = response.json()
    assert body["limit"] == 20 and body["offset"] == 0
    assert body["has_more"] is False and body["next_offset"] is None
    assert [item["transaction_id"] for item in body["items"]] == [str(tx.id) for tx in ordered]
    assert {item["type"] for item in body["items"]} == {"DEPOSIT", "BUY", "SELL"}
    for item in body["items"]:
        assert item["status"] == "SUCCEEDED"
        assert set(item) == {
            "transaction_id", "operation_id", "type", "status", "source_currency",
            "target_currency", "source_amount", "target_amount", "applied_rate",
            "rate_date", "executed_at",
        }
        assert isinstance(item["target_amount"], str)
        if item["type"] == "DEPOSIT":
            assert item["source_currency"] is item["source_amount"] is item["applied_rate"] is item["rate_date"] is None
        else:
            assert Decimal(item["applied_rate"]) == Decimal("4.00")
            assert item["rate_date"] == "2026-01-02"
    other = client.get("/api/v1/wallet/history", headers=headers(client, users[1]))
    assert len(other.json()["items"]) == 1
    assert other.json()["items"][0]["target_amount"] == "999.00"
    assert db_session.scalar(select(func.count()).select_from(Transaction)) == before
    assert not db_session.dirty


def test_history_pagination_has_stable_order_without_gaps(client, history_data):
    users, ordered = history_data
    collected = []
    for offset, expected_size, expected_next in [(0, 2, 2), (2, 2, 4), (4, 1, None)]:
        response = client.get(
            "/api/v1/wallet/history", headers=headers(client, users[0]),
            params={"limit": 2, "offset": offset},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["limit"] == 2 and body["offset"] == offset
        assert len(body["items"]) == expected_size
        assert body["next_offset"] == expected_next
        assert body["has_more"] is (expected_next is not None)
        collected.extend(item["transaction_id"] for item in body["items"])
    assert collected == [str(tx.id) for tx in ordered]
    assert len(set(collected)) == 5


@pytest.mark.parametrize("empty_owner,offset", [(True, 0), (False, 5), (False, 100)])
def test_empty_history_and_offset_past_end(client, history_data, empty_owner, offset):
    users, _ = history_data
    response = client.get(
        "/api/v1/wallet/history", headers=headers(client, users[2] if empty_owner else users[0]),
        params={"limit": 2, "offset": offset},
    )
    assert response.status_code == 200
    assert response.json() == {"items": [], "limit": 2, "offset": offset,
                               "has_more": False, "next_offset": None}


@pytest.mark.parametrize("params", [
    {"limit": 0}, {"limit": 101}, {"limit": -1}, {"limit": "abc"},
    {"offset": -1}, {"offset": "abc"}, {"offset": 2_147_483_648},
    {"user_id": str(uuid4())},
])
def test_invalid_pagination_and_owner_override_are_rejected(client, history_data, params):
    users, _ = history_data
    response = client.get("/api/v1/wallet/history", headers=headers(client, users[0]), params=params)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "VALIDATION_ERROR"


@pytest.mark.parametrize("auth", [None, "Bearer invalid"])
def test_history_requires_authentication(client, auth):
    response = client.get("/api/v1/wallet/history", headers={} if auth is None else {"Authorization": auth})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_history_reads_real_deposit_and_exchange_without_refreshing_rates(client, db_session):
    uid = uuid4()
    db_session.add(User(id=uid, login="historyflow_" + uid.hex, password_hash="test-only-placeholder"))
    db_session.commit()
    provider = Mock(spec=RateProvider)
    provider.get_current.return_value = RatesResponse(
        table_number="test/C/NBP", effective_date=datetime.now(WARSAW).date(),
        rates=[{"currency": "EUR", "bid": "3.90", "ask": "4.00"}],
    )
    client.app.dependency_overrides[get_rate_provider] = lambda: provider
    try:
        auth = headers(client, uid)
        deposit = client.post("/api/v1/wallet/deposits", headers=auth,
                              json={"operation_id": str(uuid4()), "amount": "100.00"})
        assert deposit.status_code == 201
        exchange = client.post("/api/v1/wallet/exchanges", headers=auth, json={
            "operation_id": str(uuid4()), "source_currency": "PLN",
            "target_currency": "EUR", "source_amount": "40.00",
        })
        assert exchange.status_code == 201
        before = client.get("/api/v1/wallet/history", headers=auth).json()
        assert len(before["items"]) == 2
        assert before["items"][0]["transaction_id"] == exchange.json()["transaction_id"]
        assert before["items"][1]["transaction_id"] == deposit.json()["transaction_id"]
        assert Decimal(before["items"][0]["applied_rate"]) == Decimal("4.00")
        provider.get_current.side_effect = RuntimeError("History must not call NBP")
        assert client.get("/api/v1/wallet/history", headers=auth).json() == before
        assert provider.get_current.call_count == 1
    finally:
        client.app.dependency_overrides.pop(get_rate_provider, None)


def test_history_is_documented_as_protected(client):
    schema = client.get("/openapi.json").json()
    endpoint = schema["paths"]["/api/v1/wallet/history"]["get"]
    assert endpoint["security"]
    assert {p["name"] for p in endpoint["parameters"]} == {"limit", "offset"}
