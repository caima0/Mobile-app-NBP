import json
from datetime import date
from decimal import Decimal

import httpx
import pytest

from app.core.exceptions import ExternalDataUnavailableError, RateNotFoundError
from app.integrations.nbp import NbpClient


@pytest.fixture
def nbp_payload() -> list[dict]:
    return [{
        "table": "C",
        "no": "001/C/NBP/2026",
        "effectiveDate": "2026-01-02",
        "rates": [{"currency": "euro", "code": "EUR", "bid": 4.1234, "ask": 4.2345}],
    }]


@pytest.mark.parametrize("historical", [False, True])
def test_valid_table_and_request(nbp_payload, historical):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, content=json.dumps(nbp_payload).encode())

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        client = NbpClient(http_client)
        result = (
            client.get_historical(date(2026, 1, 2))
            if historical else client.get_current()
        )

    expected_url = "https://api.nbp.pl/api/exchangerates/tables/c/"
    if historical:
        expected_url += "2026-01-02/"
    assert str(requests[0].url) == expected_url
    assert requests[0].headers["accept"] == "application/json"
    assert set(requests[0].extensions["timeout"].values()) == {5.0}
    assert result.effective_date == date(2026, 1, 2)
    assert result.rates[0].bid == Decimal("4.1234")
    assert result.model_dump(mode="json")["rates"] == [
        {"currency": "EUR", "bid": "4.1234", "ask": "4.2345"}
    ]


@pytest.mark.parametrize("status", [400, 429, 500, 503, 302])
def test_http_failures_are_unavailable(status):
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(status)
    )) as http_client:
        with pytest.raises(ExternalDataUnavailableError):
            NbpClient(http_client).get_current()


def test_no_publication_is_distinct_from_failure():
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(404)
    )) as http_client:
        with pytest.raises(RateNotFoundError):
            NbpClient(http_client).get_historical(date(2026, 1, 3))


@pytest.mark.parametrize("error_type", [httpx.ReadTimeout, httpx.ConnectError])
def test_transport_errors(error_type):
    def handler(request):
        raise error_type("Simulated network failure", request=request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as http_client:
        with pytest.raises(ExternalDataUnavailableError):
            NbpClient(http_client).get_current()


@pytest.mark.parametrize("case", [
    "invalid_json", "object", "empty", "multiple", "wrong_table",
    "empty_rates", "duplicate", "lowercase", "zero", "negative",
    "nan", "spread", "missing_field",
])
def test_invalid_source_data_is_rejected(nbp_payload, case):
    table = nbp_payload[0]
    rate = table["rates"][0]
    if case == "invalid_json":
        raw = b"not json"
    elif case == "object":
        raw = b"{}"
    elif case == "empty":
        raw = b"[]"
    elif case == "multiple":
        raw = json.dumps(nbp_payload * 2).encode()
    else:
        if case == "wrong_table":
            table["table"] = "A"
        elif case == "empty_rates":
            table["rates"] = []
        elif case == "duplicate":
            table["rates"] *= 2
        elif case == "lowercase":
            rate["code"] = "eur"
        elif case == "zero":
            rate["bid"] = 0
        elif case == "negative":
            rate["ask"] = -1
        elif case == "nan":
            rate["bid"] = "NaN"
        elif case == "spread":
            rate.update(bid=5, ask=4)
        elif case == "missing_field":
            del rate["ask"]
        raw = json.dumps(nbp_payload).encode()
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, content=raw)
    )) as http_client:
        with pytest.raises(ExternalDataUnavailableError):
            NbpClient(http_client).get_current()


def test_historical_response_must_match_requested_date(nbp_payload):
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json=nbp_payload)
    )) as http_client:
        with pytest.raises(ExternalDataUnavailableError):
            NbpClient(http_client).get_historical(date(2026, 1, 3))
