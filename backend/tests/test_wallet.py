from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models import User, WalletBalance


@pytest.fixture
def wallet_users(db_session: Session) -> list[User]:
    users = [
        User(
            id=uuid4(),
            login="wallet_" + uuid4().hex,
            password_hash="test-only-placeholder",
        )
        for _ in range(3)
    ]
    db_session.add_all(users)
    db_session.flush()

    db_session.add_all(
        [
            WalletBalance(
                user_id=users[0].id,
                currency="PLN",
                amount=Decimal("125.50"),
            ),
            WalletBalance(
                user_id=users[0].id,
                currency="EUR",
                amount=Decimal("0.00"),
            ),
            WalletBalance(
                user_id=users[1].id,
                currency="USD",
                amount=Decimal("99.99"),
            ),
        ]
    )
    db_session.commit()
    return users


def bearer_headers(client: TestClient, user: User) -> dict[str, str]:
    token = client.app.state.token_provider.issue(user.id)
    return {"Authorization": f"Bearer {token}"}


def test_wallet_returns_only_own_balances(
    client: TestClient,
    wallet_users: list[User],
) -> None:
    response = client.get(
        "/api/v1/wallet",
        headers=bearer_headers(client, wallet_users[0]),
    )

    assert response.status_code == 200
    assert response.json() == {
        "balances": [
            {"currency": "EUR", "amount": "0.00"},
            {"currency": "PLN", "amount": "125.50"},
        ]
    }

    other = client.get(
        "/api/v1/wallet",
        headers=bearer_headers(client, wallet_users[1]),
    )
    assert other.status_code == 200
    assert other.json() == {
        "balances": [{"currency": "USD", "amount": "99.99"}]
    }


def test_empty_wallet(
    client: TestClient,
    wallet_users: list[User],
) -> None:
    response = client.get(
        "/api/v1/wallet",
        headers=bearer_headers(client, wallet_users[2]),
    )

    assert response.status_code == 200
    assert response.json() == {"balances": []}


def test_query_cannot_select_another_users_wallet(
    client: TestClient,
    wallet_users: list[User],
) -> None:
    response = client.get(
        "/api/v1/wallet",
        params={"user_id": str(wallet_users[1].id)},
        headers=bearer_headers(client, wallet_users[0]),
    )

    assert response.status_code == 200
    assert response.json() == {
        "balances": [
            {"currency": "EUR", "amount": "0.00"},
            {"currency": "PLN", "amount": "125.50"},
        ]
    }


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer invalid"}],
)
def test_wallet_requires_authentication(
    client: TestClient,
    headers: dict[str, str],
) -> None:
    response = client.get("/api/v1/wallet", headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["detail"]["code"] == "INVALID_ACCESS_TOKEN"