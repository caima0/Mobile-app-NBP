from decimal import Decimal, localcontext
from uuid import uuid4

import pytest

from app.core.exceptions import ExchangeAmountLimitError, ExchangeAmountTooSmallError
from app.schemas.exchange import ExchangeRequest
from app.schemas.rates import CurrencyRate
from app.services.exchange_calculator import ExchangeCalculator
from app.services.fingerprints import exchange_fingerprint


def request(source="PLN", target="EUR", amount="100.00", operation_id=None):
    return ExchangeRequest(
        operation_id=operation_id or uuid4(), source_currency=source,
        target_currency=target, source_amount=amount,
    )


@pytest.mark.parametrize("source,target,amount,bid,ask,expected_type,expected_rate,expected_amount", [
    ("PLN", "EUR", "100.00", "3.90", "4.00", "BUY", "4.00", "25.00"),
    ("EUR", "PLN", "25.00", "3.90", "4.00", "SELL", "3.90", "97.50"),
    ("PLN", "EUR", "1.00", "1.00", "8.00", "BUY", "8.00", "0.13"),
    ("EUR", "PLN", "1.00", "1.005", "1.01", "SELL", "1.005", "1.01"),
    ("PLN", "EUR", "1.00", "2.90", "3.00", "BUY", "3.00", "0.33"),
    ("PLN", "EUR", "999999999999999999.99", "1", "1", "BUY", "1", "999999999999999999.99"),
])
def test_calculation(source, target, amount, bid, ask, expected_type, expected_rate, expected_amount):
    result = ExchangeCalculator().calculate(
        request(source, target, amount),
        CurrencyRate(currency="EUR", bid=bid, ask=ask),
    )
    assert result.type == expected_type
    assert result.applied_rate == Decimal(expected_rate)
    assert result.target_amount == Decimal(expected_amount)
    assert result.target_amount.as_tuple().exponent == -2


@pytest.mark.parametrize("source,target,bid,ask", [
    ("PLN", "EUR", "3", "4"), ("EUR", "PLN", "0.1", "0.2"),
])
def test_zero_rounded_result_is_rejected(source, target, bid, ask):
    with pytest.raises(ExchangeAmountTooSmallError):
        ExchangeCalculator().calculate(
            request(source, target, "0.01"),
            CurrencyRate(currency="EUR", bid=bid, ask=ask),
        )


@pytest.mark.parametrize("source,target,bid,ask", [
    ("PLN", "EUR", "0.1", "0.1"), ("EUR", "PLN", "2", "2"),
])
def test_amount_overflow_is_rejected(source, target, bid, ask):
    with pytest.raises(ExchangeAmountLimitError):
        ExchangeCalculator().calculate(
            request(source, target, "999999999999999999.99"),
            CurrencyRate(currency="EUR", bid=bid, ask=ask),
        )


def test_wrong_rate_currency_is_rejected():
    with pytest.raises(ValueError, match="currency"):
        ExchangeCalculator().calculate(
            request(), CurrencyRate(currency="USD", bid="3.9", ask="4"),
        )


def test_calculation_is_independent_of_caller_precision():
    value = request(amount="999999999999999999.99")
    rate = CurrencyRate(currency="EUR", bid="3.9", ask="4")
    calculator = ExchangeCalculator()
    expected = calculator.calculate(value, rate)
    with localcontext(prec=6):
        assert calculator.calculate(value, rate) == expected


def test_fingerprint_normalizes_equivalent_requests():
    original = exchange_fingerprint(request())
    assert len(original) == 64
    assert all(c in "0123456789abcdef" for c in original)
    for amount in ("100", "100.0", "100.00"):
        assert exchange_fingerprint(request(" pln ", "eur", amount)) == original


@pytest.mark.parametrize("changed", [
    request(amount="100.01"), request(target="USD"), request("EUR", "PLN"),
])
def test_fingerprint_changes_with_parameters(changed):
    assert exchange_fingerprint(changed) != exchange_fingerprint(request())
