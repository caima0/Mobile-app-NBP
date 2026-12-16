from datetime import datetime
from decimal import Decimal
from unittest.mock import Mock
from uuid import uuid4

import httpx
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
def response_loss_user():
    # Real commits and independent readers are essential for this scenario.
    # Do not use the shared SAVEPOINT-based db_session fixture here.
    engine = create_engine(
        get_settings().database_url, connect_args={"connect_timeout": 5},
    )
    uid = uuid4()
    try:
        with Session(engine) as session:
            session.add(User(
                id=uid, login="response_loss_" + uid.hex,
                password_hash="test-only-placeholder",
            ))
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


def financial_snapshot(engine, uid):
    with Session(engine) as session:
        balances = dict(session.execute(
            select(WalletBalance.currency, WalletBalance.amount)
            .where(WalletBalance.user_id == uid)
        ).tuples().all())
        operations = session.scalar(
            select(func.count()).select_from(Operation).where(Operation.user_id == uid)
        )
        transactions = session.scalar(
            select(func.count()).select_from(Transaction).where(Transaction.user_id == uid)
        )
        return balances, operations, transactions


@pytest.mark.parametrize("kind,expected_pln,expected_eur", [
    ("DEPOSIT", "110.00", "25.00"),
    ("BUY", "60.00", "35.00"),
    ("SELL", "139.00", "15.00"),
])
def test_response_lost_after_commit_is_recovered_without_duplicate_effect(
    response_loss_user, kind, expected_pln, expected_eur,
):
    engine, uid = response_loss_user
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
    application = create_app()
    application.dependency_overrides[get_rate_provider] = lambda: provider
    dropped = False
    try:
        with TestClient(application) as server:
            token = application.state.token_provider.issue(uid)

            def transport(request: httpx.Request) -> httpx.Response:
                nonlocal dropped
                response = server.request(
                    request.method, request.url.path,
                    params=request.url.params, headers=dict(request.headers),
                    content=request.content,
                )
                if request.method == "POST" and request.url.path == path and not dropped:
                    assert response.status_code == 201
                    # Check actual commit visibility from an independent connection
                    # before discarding the response at the client transport boundary.
                    with Session(engine) as observer:
                        operation = observer.get(Operation, (uid, oid))
                        assert operation is not None
                        assert operation.status == "SUCCEEDED"
                        assert operation.http_status == 201
                        assert operation.response_body == response.json()
                    dropped = True
                    raise httpx.ReadError("Simulated response loss after commit", request=request)
                return httpx.Response(
                    response.status_code, headers=response.headers,
                    content=response.content,
                )

            with httpx.Client(
                transport=httpx.MockTransport(transport), base_url="http://testserver",
                headers={"Authorization": f"Bearer {token}"},
            ) as client:
                # The caller receives a transport error, not the successful response.
                with pytest.raises(httpx.ReadError, match="response loss after commit"):
                    client.post(path, json=payload)
                assert dropped
                expected = (
                    {"PLN": Decimal(expected_pln), "EUR": Decimal(expected_eur)}, 1, 1,
                )
                assert financial_snapshot(engine, uid) == expected

                # Restoring connectivity must not need the external rate source.
                provider.get_current.side_effect = RuntimeError("Recovery must not call NBP")
                recovered = client.get(f"/api/v1/operations/{oid}")
                assert recovered.status_code == 200
                assert recovered.headers["cache-control"] == "no-store"
                outcome = recovered.json()
                assert outcome["status"] == "SUCCEEDED"
                assert outcome["type"] == kind
                assert outcome["http_status"] == 201
                assert outcome["operation_id"] == str(oid)

                repeated = client.post(path, json=payload)
                assert repeated.status_code == outcome["http_status"]
                assert repeated.json() == outcome["response_body"]
                assert financial_snapshot(engine, uid) == expected

                # Reconciliation reads show the same authoritative financial state.
                wallet = client.get("/api/v1/wallet")
                assert wallet.status_code == 200
                assert {item["currency"]: Decimal(item["amount"])
                        for item in wallet.json()["balances"]} == expected[0]
                history = client.get("/api/v1/wallet/history")
                assert history.status_code == 200
                assert len(history.json()["items"]) == 1
                assert history.json()["items"][0]["transaction_id"] == outcome["response_body"]["transaction_id"]
                assert financial_snapshot(engine, uid) == expected
                assert provider.get_current.call_count == (0 if kind == "DEPOSIT" else 1)
    finally:
        application.dependency_overrides.clear()
