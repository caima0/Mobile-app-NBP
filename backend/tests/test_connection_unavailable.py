from datetime import datetime
from decimal import Decimal
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import func, select

from app.api.dependencies import get_rate_provider
from app.integrations.nbp import RateProvider
from app.models import Operation, Transaction, User, WalletBalance
from app.schemas.rates import RatesResponse
from app.services.rates import WARSAW


@pytest.fixture
def disconnected_user(db_session):
    uid = uuid4()
    db_session.add(User(id=uid, login="disconnected_" + uid.hex,
                        password_hash="test-only-placeholder"))
    db_session.flush()
    db_session.add_all([
        WalletBalance(user_id=uid, currency="PLN", amount=Decimal("100.00")),
        WalletBalance(user_id=uid, currency="EUR", amount=Decimal("25.00")),
    ])
    db_session.commit()
    return uid


def snapshot(session, uid):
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
])
def test_connection_failure_before_submission_has_no_effect_and_retry_is_safe(
    client, db_session, disconnected_user, kind, expected_pln, expected_eur,
):
    uid = disconnected_user
    oid = uuid4()
    path = "/api/v1/wallet/deposits" if kind == "DEPOSIT" else "/api/v1/wallet/exchanges"
    payload = {"operation_id": str(oid)}
    if kind == "DEPOSIT":
        payload["amount"] = "10.00"
    else:
        payload.update(
            source_currency="PLN" if kind == "BUY" else "EUR",
            target_currency="EUR" if kind == "BUY" else "PLN",
            source_amount="40.00" if kind == "BUY" else "10.00",
        )
    provider = Mock(spec=RateProvider)
    provider.get_current.return_value = RatesResponse(
        table_number="test/C/NBP", effective_date=datetime.now(WARSAW).date(),
        rates=[{"currency": "EUR", "bid": "3.90", "ask": "4.00"}],
    )
    client.app.dependency_overrides[get_rate_provider] = lambda: provider
    online = False
    forwarded_requests = 0

    def transport(request):
        nonlocal forwarded_requests
        if not online:
            # Fail before forwarding to the ASGI application, not after a write.
            raise httpx.ConnectError("Simulated connection unavailable before submission", request=request)
        forwarded_requests += 1
        response = client.request(
            request.method, request.url.path, params=request.url.params,
            headers=dict(request.headers), content=request.content,
        )
        return httpx.Response(response.status_code, headers=response.headers,
                              content=response.content)

    token = client.app.state.token_provider.issue(uid)
    try:
        with httpx.Client(
            transport=httpx.MockTransport(transport), base_url="http://testserver",
            headers={"Authorization": f"Bearer {token}"},
        ) as network_client:
            before = snapshot(db_session, uid)
            for _ in range(2):
                with pytest.raises(httpx.ConnectError, match="before submission"):
                    network_client.post(path, json=payload)
                assert forwarded_requests == 0
                assert snapshot(db_session, uid) == before
            provider.get_current.assert_not_called()

            online = True
            unknown = network_client.get(f"/api/v1/operations/{oid}")
            assert unknown.status_code == 404
            assert unknown.json()["detail"]["code"] == "OPERATION_RESULT_NOT_FOUND"
            assert snapshot(db_session, uid) == before
            first = network_client.post(path, json=payload)
            assert first.status_code == 201
            recovered = network_client.get(f"/api/v1/operations/{oid}")
            assert recovered.status_code == 200
            assert recovered.json()["status"] == "SUCCEEDED"
            assert recovered.json()["response_body"] == first.json()
            repeated = network_client.post(path, json=payload)
            assert repeated.status_code == 201
            assert repeated.json() == first.json()
            assert snapshot(db_session, uid) == (
                {"PLN": Decimal(expected_pln), "EUR": Decimal(expected_eur)}, 1, 1,
            )
            assert provider.get_current.call_count == (0 if kind == "DEPOSIT" else 1)
    finally:
        client.app.dependency_overrides.pop(get_rate_provider, None)
