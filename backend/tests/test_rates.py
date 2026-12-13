from datetime import date, datetime, timedelta
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_current_user, get_rate_provider
from app.core.exceptions import ExternalDataUnavailableError, RateNotFoundError
from app.integrations.nbp import RateProvider
from app.main import create_app
from app.schemas.auth import UserResponse
from app.schemas.rates import RatesResponse
from app.services.rates import FIRST_SUPPORTED_DATE, WARSAW


@pytest.fixture
def rates_api():
    # These API contract tests do not need PostgreSQL or the real NBP service.
    application = create_app()
    provider = Mock(spec=RateProvider)
    response = RatesResponse(
        table_number="001/C/NBP/2026", effective_date="2026-01-02",
        rates=[{"currency": "EUR", "bid": "4.1234", "ask": "4.2345"}],
    )
    provider.get_current.return_value = response
    provider.get_historical.return_value = response
    application.dependency_overrides[get_rate_provider] = lambda: provider
    application.dependency_overrides[get_current_user] = lambda: UserResponse(
        id=uuid4(), login="test_user", created_at=datetime.now(WARSAW)
    )
    try:
        with TestClient(application) as client:
            yield client, provider, application
    finally:
        application.dependency_overrides.clear()


def test_current_and_historical_rates(rates_api):
    client, provider, _ = rates_api
    current = client.get("/api/v1/rates/current")
    historical = client.get("/api/v1/rates/history/2026-01-02")
    assert current.status_code == historical.status_code == 200
    assert current.json() == historical.json()
    assert current.json()["rates"] == [
        {"currency": "EUR", "bid": "4.1234", "ask": "4.2345"}
    ]
    assert current.json()["effective_date"] == "2026-01-02"
    assert current.json()["source"] == "NBP"
    assert current.json()["table"] == "C"
    provider.get_current.assert_called_once_with()
    provider.get_historical.assert_called_once_with(date(2026, 1, 2))


@pytest.mark.parametrize("case", ["malformed", "before_archive", "future"])
def test_invalid_dates_do_not_call_nbp(rates_api, case):
    client, provider, _ = rates_api
    values = {
        "malformed": "not-a-date",
        "before_archive": (FIRST_SUPPORTED_DATE - timedelta(days=1)).isoformat(),
        "future": (datetime.now(WARSAW).date() + timedelta(days=1)).isoformat(),
    }
    response = client.get("/api/v1/rates/history/" + values[case])
    assert response.status_code == 422
    expected = "VALIDATION_ERROR" if case == "malformed" else "INVALID_RATE_DATE"
    assert response.json()["detail"]["code"] == expected
    provider.get_historical.assert_not_called()


@pytest.mark.parametrize("publication_date", [FIRST_SUPPORTED_DATE, None])
def test_date_boundaries_are_accepted(rates_api, publication_date):
    client, provider, _ = rates_api
    requested = publication_date or datetime.now(WARSAW).date()
    assert client.get(f"/api/v1/rates/history/{requested.isoformat()}").status_code == 200
    provider.get_historical.assert_called_once_with(requested)


@pytest.mark.parametrize("path,method", [
    ("/api/v1/rates/current", "get_current"),
    ("/api/v1/rates/history/2026-01-02", "get_historical"),
])
@pytest.mark.parametrize("error,status,code", [
    (RateNotFoundError, 404, "RATE_NOT_FOUND"),
    (ExternalDataUnavailableError, 503, "NBP_UNAVAILABLE"),
])
def test_domain_errors_have_clear_http_responses(rates_api, path, method, error, status, code):
    client, provider, _ = rates_api
    getattr(provider, method).side_effect = error
    response = client.get(path)
    assert response.status_code == status
    assert response.json()["detail"]["code"] == code


@pytest.mark.parametrize("path", [
    "/api/v1/rates/current", "/api/v1/rates/history/2026-01-02",
])
def test_rates_require_authentication(rates_api, path):
    client, provider, application = rates_api
    del application.dependency_overrides[get_current_user]
    response = client.get(path)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    provider.get_current.assert_not_called()
    provider.get_historical.assert_not_called()


def test_rate_endpoints_document_bearer_authentication(rates_api):
    client, _, _ = rates_api
    schema = client.get("/openapi.json").json()
    for path in ("/api/v1/rates/current", "/api/v1/rates/history/{publication_date}"):
        assert schema["paths"][path]["get"]["security"]
