from datetime import datetime
from decimal import Decimal
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.api.dependencies import get_rate_provider
from app.core.exceptions import ExternalDataUnavailableError, RateNotFoundError
from app.integrations.nbp import RateProvider
from app.models import Operation, Transaction, User, WalletBalance
from app.schemas.rates import RatesResponse
from app.services.rates import WARSAW


@pytest.fixture
def exchange_api(client, db_session):
    uid = uuid4()
    db_session.add(User(id=uid, login="exchangeapi_" + uid.hex, password_hash="test-only-placeholder"))
    db_session.flush()
    db_session.add(WalletBalance(user_id=uid, currency="PLN", amount=Decimal("100.00")))
    db_session.commit()
    provider = Mock(spec=RateProvider)
    provider.get_current.return_value = RatesResponse(
        table_number="test/C/NBP", effective_date=datetime.now(WARSAW).date(),
        rates=[{"currency": "EUR", "bid": "3.90", "ask": "4.00"}],
    )
    client.app.dependency_overrides[get_rate_provider] = lambda: provider
    token = client.app.state.token_provider.issue(uid)
    try:
        yield client, uid, {"Authorization": f"Bearer {token}"}, provider
    finally:
        client.app.dependency_overrides.pop(get_rate_provider, None)


def payload(**changes):
    return {
        "operation_id": str(uuid4()), "source_currency": "PLN",
        "target_currency": "EUR", "source_amount": "40.00", **changes,
    }


def test_buy_sell_and_replay_through_http(exchange_api, db_session):
    client, uid, headers, provider = exchange_api
    value = payload()
    first = client.post("/api/v1/wallet/exchanges", headers=headers, json=value)
    assert first.status_code == 201
    assert first.json()["type"] == "BUY"
    assert first.json()["source_amount"] == "40.00"
    assert first.json()["target_amount"] == "10.00"
    assert first.json()["applied_rate"] == "4.00"
    provider.get_current.side_effect = ExternalDataUnavailableError
    repeated = client.post("/api/v1/wallet/exchanges", headers=headers, json=value)
    assert repeated.status_code == 201 and repeated.json() == first.json()
    conflict = client.post("/api/v1/wallet/exchanges", headers=headers, json={**value, "source_amount": "41"})
    assert conflict.status_code == 409 and conflict.json()["detail"]["code"] == "OPERATION_CONFLICT"
    provider.get_current.assert_called_once_with()
    provider.get_current.side_effect = None
    sold = client.post("/api/v1/wallet/exchanges", headers=headers, json=payload(
        source_currency="EUR", target_currency="PLN", source_amount="10.00",
    ))
    assert sold.status_code == 201 and sold.json()["type"] == "SELL"
    assert sold.json()["target_amount"] == "39.00"
    wallet = client.get("/api/v1/wallet", headers=headers)
    assert wallet.json() == {"balances": [
        {"currency": "EUR", "amount": "0.00"}, {"currency": "PLN", "amount": "99.00"},
    ]}
    assert db_session.scalar(select(func.count()).select_from(Transaction).where(Transaction.user_id == uid)) == 2


@pytest.mark.parametrize("changes,code,status", [
    ({"source_amount": "101.00"}, "INSUFFICIENT_FUNDS", 409),
    ({"target_currency": "CHF"}, "UNSUPPORTED_CURRENCY", 422),
    ({"source_amount": "0.01"}, "EXCHANGE_AMOUNT_TOO_SMALL", 409),
    ({"source_amount": "0"}, "VALIDATION_ERROR", 422),
    ({"target_currency": "PLN"}, "VALIDATION_ERROR", 422),
    ({"applied_rate": "1.00"}, "VALIDATION_ERROR", 422),
    ({"user_id": str(uuid4())}, "VALIDATION_ERROR", 422),
])
def test_exchange_errors_do_not_spend_funds(exchange_api, db_session, changes, code, status):
    client, uid, headers, _ = exchange_api
    response = client.post("/api/v1/wallet/exchanges", headers=headers, json=payload(**changes))
    assert response.status_code == status and response.json()["detail"]["code"] == code
    assert db_session.get(WalletBalance, (uid, "PLN")).amount == Decimal("100.00")
    assert db_session.scalar(select(func.count()).select_from(Transaction).where(Transaction.user_id == uid)) == 0


@pytest.mark.parametrize("error,status,code", [
    (ExternalDataUnavailableError, 503, "NBP_UNAVAILABLE"),
    (RateNotFoundError, 404, "RATE_NOT_FOUND"),
])
def test_nbp_failure_has_no_saved_exchange(exchange_api, db_session, error, status, code):
    client, uid, headers, provider = exchange_api
    provider.get_current.side_effect = error
    response = client.post("/api/v1/wallet/exchanges", headers=headers, json=payload())
    assert response.status_code == status and response.json()["detail"]["code"] == code
    assert db_session.scalar(select(func.count()).select_from(Operation).where(Operation.user_id == uid)) == 0
    assert db_session.get(WalletBalance, (uid, "PLN")).amount == Decimal("100.00")


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer invalid"}])
def test_exchange_requires_authentication(exchange_api, headers):
    client, _, _, provider = exchange_api
    response = client.post("/api/v1/wallet/exchanges", headers=headers, json=payload())
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    provider.get_current.assert_not_called()


def test_exchange_is_documented_as_protected(exchange_api):
    client, _, _, _ = exchange_api
    schema = client.get("/openapi.json").json()
    assert schema["paths"]["/api/v1/wallet/exchanges"]["post"]["security"]
