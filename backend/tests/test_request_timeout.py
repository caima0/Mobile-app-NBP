from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from decimal import Decimal
from threading import Event
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.orm import Session

from app.api.dependencies import get_rate_provider, get_unit_of_work
from app.core.config import get_settings
from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.integrations.nbp import RateProvider
from app.main import create_app
from app.models import Operation, Transaction, User, WalletBalance
from app.schemas.rates import RatesResponse
from app.services.rates import WARSAW


@pytest.fixture
def timeout_user():
    engine = create_engine(
        get_settings().database_url, connect_args={"connect_timeout": 5},
    )
    uid = uuid4()
    try:
        with Session(engine) as session:
            session.add(User(id=uid, login="timeout_" + uid.hex,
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
])
def test_client_timeout_does_not_cancel_pending_operation(
    timeout_user, kind, expected_pln, expected_eur,
):
    engine, uid = timeout_user
    oid = uuid4()
    ready_to_commit = Event()
    allow_commit = Event()
    pending = []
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

    class PausedCommitUnitOfWork(SqlAlchemyUnitOfWork):
        def commit(self):
            # The financial writes reach PostgreSQL but remain uncommitted.
            self.flush()
            ready_to_commit.set()
            if not allow_commit.wait(timeout=10):
                raise RuntimeError("Test did not release the commit barrier")
            super().commit()

    application = create_app()

    def override_unit_of_work():
        with application.state.database.session() as session:
            yield PausedCommitUnitOfWork(session)

    provider = Mock(spec=RateProvider)
    provider.get_current.return_value = RatesResponse(
        table_number="test/C/NBP", effective_date=datetime.now(WARSAW).date(),
        rates=[{"currency": "EUR", "bid": "3.90", "ask": "4.00"}],
    )
    application.dependency_overrides[get_unit_of_work] = override_unit_of_work
    application.dependency_overrides[get_rate_provider] = lambda: provider
    try:
        with TestClient(application) as server, ThreadPoolExecutor(max_workers=1) as pool:
            token = application.state.token_provider.issue(uid)

            def forward(request):
                return server.request(
                    request.method, request.url.path, params=request.url.params,
                    headers=dict(request.headers), content=request.content,
                )

            def transport(request):
                if request.method == "POST" and request.url.path == path and not pending:
                    pending.append(pool.submit(forward, request))
                    assert ready_to_commit.wait(timeout=5)
                    try:
                        response = pending[0].result(timeout=0.01)
                    except TimeoutError:
                        # The client stops waiting; the server task is not cancelled.
                        raise httpx.ReadTimeout("Simulated client deadline before commit", request=request) from None
                    raise AssertionError(f"Operation unexpectedly finished: {response.status_code}")
                response = forward(request)
                return httpx.Response(response.status_code, headers=response.headers,
                                      content=response.content)

            try:
                with httpx.Client(
                    transport=httpx.MockTransport(transport), base_url="http://testserver",
                    headers={"Authorization": f"Bearer {token}"},
                ) as client:
                    with pytest.raises(httpx.ReadTimeout, match="deadline before commit"):
                        client.post(path, json=payload)
                    assert not pending[0].cancelled()
                    assert not pending[0].done()

                    # A separate read sees neither a final result nor partial balances.
                    unknown = client.get(f"/api/v1/operations/{oid}")
                    assert unknown.status_code == 404
                    assert unknown.json()["detail"]["code"] == "OPERATION_RESULT_NOT_FOUND"
                    assert unknown.headers["cache-control"] == "no-store"
                    assert snapshot(engine, uid) == (
                        {"PLN": Decimal("100.00"), "EUR": Decimal("25.00")}, 0, 0,
                    )

                    allow_commit.set()
                    late_response = pending[0].result(timeout=5)
                    assert late_response.status_code == 201
                    provider.get_current.side_effect = RuntimeError("Recovery must not call NBP")
                    recovered = client.get(f"/api/v1/operations/{oid}")
                    assert recovered.status_code == 200
                    assert recovered.json()["status"] == "SUCCEEDED"
                    assert recovered.json()["type"] == kind
                    assert recovered.json()["http_status"] == 201
                    assert recovered.json()["response_body"] == late_response.json()

                    repeated = client.post(path, json=payload)
                    assert repeated.status_code == 201
                    assert repeated.json() == recovered.json()["response_body"]
                    assert snapshot(engine, uid) == (
                        {"PLN": Decimal(expected_pln), "EUR": Decimal(expected_eur)}, 1, 1,
                    )
                    assert provider.get_current.call_count == (0 if kind == "DEPOSIT" else 1)
            finally:
                # Release the worker even when an assertion fails, before closing the app.
                allow_commit.set()
                for future in pending:
                    future.result(timeout=15)
    finally:
        application.dependency_overrides.clear()
