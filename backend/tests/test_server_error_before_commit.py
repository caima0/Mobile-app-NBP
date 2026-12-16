from datetime import datetime
from decimal import Decimal
from unittest.mock import Mock
from uuid import uuid4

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
def server_error_user():
    # Real commits and independent readers are essential for this scenario.
    # Do not use the shared SAVEPOINT-based db_session fixture here.
    engine = create_engine(
        get_settings().database_url, connect_args={"connect_timeout": 5},
    )
    uid = uuid4()
    try:
        with Session(engine) as session:
            session.add(User(
                id=uid, login="server_error_" + uid.hex,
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
def test_server_error_before_commit_rolls_back_and_allows_safe_retry(
    server_error_user, kind, expected_pln, expected_eur,
):
    engine, uid = server_error_user
    oid = uuid4()
    initial = ({"PLN": Decimal("100.00"), "EUR": Decimal("25.00")}, 0, 0)
    expected = ({"PLN": Decimal(expected_pln), "EUR": Decimal(expected_eur)}, 1, 1)
    injected = []
    rolled_back = []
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

    class FailingCommitUnitOfWork(SqlAlchemyUnitOfWork):
        failed = False

        def commit(self):
            if not injected:
                self.flush()
                # Verify all financial writes actually reached the transaction.
                balances = dict(self._session.execute(
                    select(WalletBalance.currency, WalletBalance.amount)
                    .where(WalletBalance.user_id == uid)
                ).tuples().all())
                assert balances == expected[0]
                operation = self._session.get(Operation, (uid, oid))
                assert operation is not None
                assert operation.status == "SUCCEEDED"
                assert self._session.scalar(
                    select(func.count()).select_from(Transaction)
                    .where(Transaction.user_id == uid, Transaction.operation_id == oid)
                ) == 1
                # Independent readers still see only the previously committed state.
                assert financial_snapshot(engine, uid) == initial
                self.failed = True
                injected.append(oid)
                raise RuntimeError("Simulated server failure before commit")
            super().commit()

        def rollback(self):
            super().rollback()
            if self.failed:
                rolled_back.append(oid)
                self.failed = False

    application = create_app()

    def override_unit_of_work():
        with application.state.database.session() as session:
            yield FailingCommitUnitOfWork(session)

    provider = Mock(spec=RateProvider)
    provider.get_current.return_value = RatesResponse(
        table_number="test/C/NBP", effective_date=datetime.now(WARSAW).date(),
        rates=[{"currency": "EUR", "bid": "3.90", "ask": "4.00"}],
    )
    application.dependency_overrides[get_unit_of_work] = override_unit_of_work
    application.dependency_overrides[get_rate_provider] = lambda: provider
    try:
        with TestClient(application, raise_server_exceptions=False) as client:
            client.headers["Authorization"] = (
                f"Bearer {application.state.token_provider.issue(uid)}"
            )
            failed = client.post(path, json=payload)
            assert failed.status_code == 500
            assert injected == [oid]
            # Prove the service called rollback, rather than relying on session close.
            assert rolled_back == [oid]
            assert financial_snapshot(engine, uid) == initial

            missing = client.get(f"/api/v1/operations/{oid}")
            assert missing.status_code == 404
            assert missing.json()["detail"]["code"] == "OPERATION_RESULT_NOT_FOUND"
            assert missing.headers["cache-control"] == "no-store"

            # The fault is one-shot. Retry the original intent with the same ID.
            retried = client.post(path, json=payload)
            assert retried.status_code == 201
            assert financial_snapshot(engine, uid) == expected

            provider.get_current.side_effect = RuntimeError("Replay must not call NBP")
            recovered = client.get(f"/api/v1/operations/{oid}")
            assert recovered.status_code == 200
            assert recovered.json()["status"] == "SUCCEEDED"
            assert recovered.json()["type"] == kind
            assert recovered.json()["http_status"] == 201
            assert recovered.json()["response_body"] == retried.json()

            repeated = client.post(path, json=payload)
            assert repeated.status_code == 201
            assert repeated.json() == retried.json()
            assert financial_snapshot(engine, uid) == expected
            assert injected == rolled_back == [oid]
            assert provider.get_current.call_count == (0 if kind == "DEPOSIT" else 2)
    finally:
        application.dependency_overrides.clear()
