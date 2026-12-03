from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings


@pytest.fixture
def registered_user(client: TestClient) -> dict:
    login = "login_" + uuid4().hex
    password = " Example-password-123 "

    response = client.post(
        "/api/v1/auth/register",
        json={"login": login, "password": password},
    )
    assert response.status_code == 201

    return {
        "profile": response.json(),
        "login": login,
        "password": password,
    }


def test_login_and_current_user(
    client: TestClient,
    registered_user: dict,
) -> None:
    response = client.post(
        "/api/v1/auth/login",
        json={
            "login": f" {registered_user['login'].upper()} ",
            "password": registered_user["password"],
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"access_token", "token_type"}
    assert body["token_type"] == "bearer"

    profile = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )

    assert profile.status_code == 200
    assert profile.json() == registered_user["profile"]


def test_wrong_credentials_have_same_error(
    client: TestClient,
    registered_user: dict,
) -> None:
    responses = []

    for login, password in [
        (registered_user["login"], "wrong-password"),
        ("missing_" + uuid4().hex, registered_user["password"]),
    ]:
        response = client.post(
            "/api/v1/auth/login",
            json={"login": login, "password": password},
        )
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
        responses.append(response.json())

    assert responses[0] == responses[1]
    assert responses[0]["detail"]["code"] == "INVALID_CREDENTIALS"


@pytest.mark.parametrize(
    "authorization",
    [None, "Basic invalid", "Bearer invalid"],
)
def test_missing_or_invalid_token(
    client: TestClient,
    authorization: str | None,
) -> None:
    headers = (
        {"Authorization": authorization}
        if authorization is not None
        else {}
    )

    response = client.get("/api/v1/auth/me", headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["detail"]["code"] == "INVALID_ACCESS_TOKEN"


@pytest.mark.parametrize("case", ["expired", "forged", "missing_user"])
def test_rejected_signed_tokens(
    client: TestClient,
    registered_user: dict,
    case: str,
) -> None:
    settings = get_settings()
    now = datetime.now(timezone.utc)

    payload = {
        "sub": registered_user["profile"]["id"],
        "iat": now,
        "exp": now + timedelta(minutes=5),
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "jti": str(uuid4()),
        "token_type": "access",
    }
    key = settings.jwt_secret.get_secret_value()

    if case == "expired":
        payload["exp"] = now - timedelta(seconds=5)
    elif case == "forged":
        key = "test-only-wrong-signing-key-" + uuid4().hex
    elif case == "missing_user":
        payload["sub"] = str(uuid4())

    token = jwt.encode(payload, key, algorithm="HS256")
    response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["detail"]["code"] == "INVALID_ACCESS_TOKEN"