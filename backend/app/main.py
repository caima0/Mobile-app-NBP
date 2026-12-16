from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.auth import router as auth_router
from app.api.health import router as health_router
from app.api.operations import router as operations_router
from app.api.rates import router as rates_router
from app.api.wallet import router as wallet_router
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    ExternalDataUnavailableError,
    InvalidRateDateError,
    RateNotFoundError,
)
from app.db.database import Database
from app.integrations.nbp import NbpClient
from app.security.passwords import Argon2PasswordHasher
from app.security.tokens import JwtTokenProvider


def create_app(settings: Settings | None = None) -> FastAPI:
    if settings is None:
        settings = get_settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        database = Database(settings.database_url)
        application.state.database = database
        application.state.password_hasher = Argon2PasswordHasher()
        application.state.token_provider = JwtTokenProvider(
            secret=settings.jwt_secret,
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            lifetime_minutes=settings.access_token_expire_minutes,
        )

        try:
            with httpx.Client(timeout=5.0, follow_redirects=False) as http_client:
                application.state.rate_provider = NbpClient(http_client)
                yield
        finally:
            database.dispose()

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        debug=settings.debug,
        lifespan=lifespan,
    )

    @application.exception_handler(RateNotFoundError)
    async def rate_not_found_handler(
        request: Request, error: RateNotFoundError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={"detail": {
                "code": "RATE_NOT_FOUND",
                "message": "No rates were published for the requested date.",
            }},
        )

    @application.exception_handler(ExternalDataUnavailableError)
    async def external_data_error_handler(
        request: Request, error: ExternalDataUnavailableError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"detail": {
                "code": "NBP_UNAVAILABLE",
                "message": "Exchange rate data is temporarily unavailable.",
            }},
        )

    @application.exception_handler(InvalidRateDateError)
    async def invalid_rate_date_handler(
        request: Request, error: InvalidRateDateError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": {
                "code": "INVALID_RATE_DATE",
                "message": "Date must be between 2002-01-02 and today in Europe/Warsaw.",
            }},
        )

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request,
        error: RequestValidationError,
    ) -> JSONResponse:
        errors = [
            {
                "location": list(item["loc"]),
                "message": item["msg"],
                "type": item["type"],
            }
            for item in error.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "detail": {
                    "code": "VALIDATION_ERROR",
                    "message": "Request validation failed.",
                    "errors": errors,
                }
            },
        )

    application.include_router(health_router, prefix="/api/v1")
    application.include_router(auth_router, prefix="/api/v1")
    application.include_router(wallet_router, prefix="/api/v1")
    application.include_router(rates_router, prefix="/api/v1")
    application.include_router(operations_router, prefix="/api/v1")
    return application


app = create_app()
