from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from threading import Barrier
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ExternalDataUnavailableError, OperationConflictError
from app.db.unit_of_work import SqlAlchemyUnitOfWork
from app.models import Operation, Transaction, User, WalletBalance
from app.schemas.exchange import ExchangeRequest
from app.schemas.deposit import DepositRequest
from app.schemas.rates import RatesResponse
from app.services.exchange import ExchangeService, MAX_RATE_AGE_DAYS
from app.services.exchange_calculator import ExchangeCalculator, MAX_EXCHANGE_AMOUNT
from app.services.deposit import DepositService
from app.services.rates import RateService, WARSAW


@pytest.fixture
def exchange_setup(db_session):
    user_id = uuid4()
    db_session.add(User(id=user_id, login="exchange_" + user_id.hex, password_hash="test-only-placeholder"))
    db_session.flush()
    db_session.add_all([
        WalletBalance(user_id=user_id, currency="PLN", amount=Decimal("100.00")),
        WalletBalance(user_id=user_id, currency="EUR", amount=Decimal("25.00")),
    ])
    db_session.commit()
    rates = Mock(spec=RateService)
    rates.get_current.return_value = RatesResponse(
        table_number="test/C/NBP", effective_date=datetime.now(WARSAW).date(),
        rates=[
            {"currency": "EUR", "bid": "3.90", "ask": "4.00"},
            {"currency": "USD", "bid": "3.50", "ask": "4.00"},
        ],
    )
    uow = SqlAlchemyUnitOfWork(db_session)
    service = ExchangeService(uow, rates, ExchangeCalculator())
    return user_id, service, rates, uow


def request(source="PLN", target="EUR", amount="100.00", operation_id=None):
    return ExchangeRequest(operation_id=operation_id or uuid4(), source_currency=source,
                           target_currency=target, source_amount=amount)


def count(session, model, uid):
    return session.scalar(select(func.count()).select_from(model).where(model.user_id == uid))


@pytest.mark.parametrize("source,target,amount,expected_pln,expected_eur,type_,rate", [
    ("PLN", "EUR", "100.00", "0.00", "50.00", "BUY", "4.00"),
    ("EUR", "PLN", "25.00", "197.50", "0.00", "SELL", "3.90"),
])
def test_exchange_changes_both_balances_and_records_history(
    db_session, exchange_setup, source, target, amount, expected_pln, expected_eur, type_, rate,
):
    uid, service, _, _ = exchange_setup
    value = request(source, target, amount)
    result = service.exchange(uid, value)
    assert result.http_status == 201
    assert result.body["type"] == type_
    assert Decimal(result.body["applied_rate"]) == Decimal(rate)
    assert db_session.get(WalletBalance, (uid, "PLN")).amount == Decimal(expected_pln)
    assert db_session.get(WalletBalance, (uid, "EUR")).amount == Decimal(expected_eur)
    assert count(db_session, Operation, uid) == count(db_session, Transaction, uid) == 1
    transaction = db_session.scalar(select(Transaction).where(Transaction.user_id == uid))
    assert transaction.applied_rate == Decimal(rate)
    assert transaction.source_amount == Decimal(amount)
    assert transaction.rate_date == datetime.now(WARSAW).date()


def test_target_balance_is_created(db_session, exchange_setup):
    uid, service, _, _ = exchange_setup
    assert service.exchange(uid, request(target="USD", amount="40.00")).http_status == 201
    assert db_session.get(WalletBalance, (uid, "USD")).amount == Decimal("10.00")


def test_replay_does_not_depend_on_nbp_and_conflicting_parameters_fail(db_session, exchange_setup):
    uid, service, rates, _ = exchange_setup
    value = request(amount="40.00")
    first = service.exchange(uid, value)
    rates.get_current.side_effect = ExternalDataUnavailableError
    assert service.exchange(uid, value) == first
    rates.get_current.assert_called_once_with()
    with pytest.raises(OperationConflictError):
        service.exchange(uid, request(amount="41.00", operation_id=value.operation_id))
    assert count(db_session, Transaction, uid) == 1


@pytest.mark.parametrize("value,code,status", [
    (request(amount="100.01"), "INSUFFICIENT_FUNDS", 409),
    (request("USD", "PLN", "1.00"), "INSUFFICIENT_FUNDS", 409),
    (request(target="CHF"), "UNSUPPORTED_CURRENCY", 422),
    (request(amount="0.01"), "EXCHANGE_AMOUNT_TOO_SMALL", 409),
])
def test_business_rejections_are_saved_without_balance_changes(db_session, exchange_setup, value, code, status):
    uid, service, _, _ = exchange_setup
    result = service.exchange(uid, value)
    assert result.http_status == status and result.body["detail"]["code"] == code
    assert db_session.get(WalletBalance, (uid, "PLN")).amount == Decimal("100.00")
    assert db_session.get(WalletBalance, (uid, "EUR")).amount == Decimal("25.00")
    assert count(db_session, Transaction, uid) == 0
    assert db_session.get(Operation, (uid, value.operation_id)).status == "REJECTED"
    assert service.exchange(uid, value) == result


@pytest.mark.parametrize("age", [-1, MAX_RATE_AGE_DAYS + 1])
def test_invalid_rate_age_has_no_financial_effect(db_session, exchange_setup, age):
    uid, service, rates, _ = exchange_setup
    rates.get_current.return_value.effective_date = datetime.now(WARSAW).date() - timedelta(days=age)
    with pytest.raises(ExternalDataUnavailableError):
        service.exchange(uid, request())
    assert count(db_session, Operation, uid) == count(db_session, Transaction, uid) == 0
    assert db_session.get(WalletBalance, (uid, "PLN")).amount == Decimal("100.00")


def test_oldest_allowed_rate_is_accepted(exchange_setup):
    uid, service, rates, _ = exchange_setup
    rates.get_current.return_value.effective_date = datetime.now(WARSAW).date() - timedelta(days=MAX_RATE_AGE_DAYS)
    assert service.exchange(uid, request()).http_status == 201


def test_nbp_request_has_no_open_database_transaction(db_session, exchange_setup):
    uid, service, rates, _ = exchange_setup
    table = rates.get_current.return_value

    def fetch():
        assert not db_session.in_transaction()
        return table

    rates.get_current.side_effect = fetch
    assert service.exchange(uid, request()).http_status == 201


def test_history_failure_rolls_back_both_balances_and_result(db_session, exchange_setup, monkeypatch):
    uid, service, _, uow = exchange_setup
    value = request()

    def fail(_):
        raise RuntimeError("Simulated history failure")

    monkeypatch.setattr(uow.transactions, "add", fail)
    with pytest.raises(RuntimeError, match="Simulated history failure"):
        service.exchange(uid, value)
    assert db_session.get(Operation, (uid, value.operation_id)) is None
    assert count(db_session, Transaction, uid) == 0
    assert db_session.get(WalletBalance, (uid, "PLN")).amount == Decimal("100.00")
    assert db_session.get(WalletBalance, (uid, "EUR")).amount == Decimal("25.00")


def test_target_balance_overflow_is_rejected(db_session, exchange_setup):
    uid, service, _, _ = exchange_setup
    db_session.get(WalletBalance, (uid, "EUR")).amount = MAX_EXCHANGE_AMOUNT
    db_session.commit()
    result = service.exchange(uid, request())
    assert result.http_status == 409
    assert result.body["detail"]["code"] == "BALANCE_LIMIT_EXCEEDED"
    assert db_session.get(WalletBalance, (uid, "PLN")).amount == Decimal("100.00")
    assert db_session.get(WalletBalance, (uid, "EUR")).amount == MAX_EXCHANGE_AMOUNT
    assert count(db_session, Transaction, uid) == 0


def test_deposit_id_cannot_be_reused_for_exchange(db_session, exchange_setup):
    uid, service, rates, uow = exchange_setup
    oid = uuid4()
    DepositService(uow).deposit(uid, DepositRequest(operation_id=oid, amount="1.00"))
    with pytest.raises(OperationConflictError):
        service.exchange(uid, request(operation_id=oid))
    rates.get_current.assert_not_called()
    assert db_session.get(WalletBalance, (uid, "PLN")).amount == Decimal("101.00")
    assert count(db_session, Transaction, uid) == 1


def test_saved_insufficient_funds_result_survives_later_deposit(db_session, exchange_setup):
    uid, service, rates, uow = exchange_setup
    value = request(amount="120.00")
    rejected = service.exchange(uid, value)
    assert rejected.body["detail"]["code"] == "INSUFFICIENT_FUNDS"
    DepositService(uow).deposit(uid, DepositRequest(operation_id=uuid4(), amount="50.00"))
    rates.get_current.side_effect = ExternalDataUnavailableError
    assert service.exchange(uid, value) == rejected
    rates.get_current.assert_called_once_with()
    assert db_session.get(WalletBalance, (uid, "PLN")).amount == Decimal("150.00")
    assert db_session.get(WalletBalance, (uid, "EUR")).amount == Decimal("25.00")
    assert count(db_session, Transaction, uid) == 1


@pytest.mark.parametrize("duplicate", [True, False])
def test_parallel_exchanges_cannot_double_spend(duplicate):
    engine = create_engine(get_settings().database_url, connect_args={"connect_timeout": 5})
    uid = uuid4()
    barrier = Barrier(2)
    common_id = uuid4()
    table = RatesResponse(
        table_number="test/C/NBP", effective_date=datetime.now(WARSAW).date(),
        rates=[{"currency": "EUR", "bid": "3.90", "ask": "4.00"}],
    )
    try:
        with Session(engine) as session:
            session.add(User(id=uid, login="parallel_exchange_" + uid.hex, password_hash="test-only-placeholder"))
            session.flush()
            session.add(WalletBalance(user_id=uid, currency="PLN", amount=Decimal("100.00")))
            session.commit()

        def run(_):
            rates = Mock(spec=RateService)

            def fetch():
                # Both requests pass the initial lookup before either can write.
                barrier.wait(timeout=5)
                return table

            rates.get_current.side_effect = fetch
            with Session(engine) as session:
                uow = SqlAlchemyUnitOfWork(session)
                value = request(amount="80.00", operation_id=common_id if duplicate else uuid4())
                return ExchangeService(uow, rates, ExchangeCalculator()).exchange(uid, value)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(run, range(2)))
        if duplicate:
            assert results[0] == results[1]
            assert results[0].http_status == 201
        else:
            assert sorted(result.http_status for result in results) == [201, 409]
        with Session(engine) as session:
            assert session.get(WalletBalance, (uid, "PLN")).amount == Decimal("20.00")
            assert session.get(WalletBalance, (uid, "EUR")).amount == Decimal("20.00")
            assert count(session, Transaction, uid) == 1
            assert count(session, Operation, uid) == (1 if duplicate else 2)
    finally:
        try:
            with Session(engine) as session:
                for model in (Transaction, Operation, WalletBalance):
                    session.execute(delete(model).where(model.user_id == uid))
                session.execute(delete(User).where(User.id == uid))
                session.commit()
        finally:
            engine.dispose()
