from datetime import datetime, timedelta, timezone
from typing import Protocol
from uuid import UUID, uuid4

import jwt
from jwt.exceptions import InvalidTokenError
from pydantic import SecretStr

from app.core.exceptions import InvalidAccessTokenError


class TokenProvider(Protocol):
    def issue(self, user_id: UUID) -> str:
        ...

    def verify(self, token: str) -> UUID:
        ...


class JwtTokenProvider:
    def __init__(
        self,
        secret: SecretStr,
        issuer: str,
        audience: str,
        lifetime_minutes: int,
    ) -> None:
        self._secret = secret
        self._issuer = issuer
        self._audience = audience
        self._lifetime = timedelta(minutes=lifetime_minutes)

    def issue(self, user_id: UUID) -> str:
        now = datetime.now(timezone.utc)

        payload = {
            "sub": str(user_id),
            "iat": now,
            "exp": now + self._lifetime,
            "iss": self._issuer,
            "aud": self._audience,
            "jti": str(uuid4()),
            "token_type": "access",
        }

        return jwt.encode(
            payload,
            self._secret.get_secret_value(),
            algorithm="HS256",
        )

    def verify(self, token: str) -> UUID:
        try:
            payload = jwt.decode(
                token,
                self._secret.get_secret_value(),
                algorithms=["HS256"],
                issuer=self._issuer,
                audience=self._audience,
                options={
                    "require": [
                        "sub",
                        "iat",
                        "exp",
                        "iss",
                        "aud",
                        "jti",
                        "token_type",
                    ],
                },
            )

            if payload["token_type"] != "access":
                raise InvalidAccessTokenError()

            return UUID(payload["sub"])

        except (InvalidTokenError, ValueError, TypeError):
            raise InvalidAccessTokenError() from None