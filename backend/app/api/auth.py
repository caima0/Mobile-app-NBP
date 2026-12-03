from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import (
    get_auth_service,
    get_current_user,
    get_token_provider,
)
from app.core.exceptions import InvalidCredentialsError, LoginAlreadyExistsError
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.security.tokens import TokenProvider
from app.services.auth import AuthService


router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    request: RegisterRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> UserResponse:
    try:
        return service.register(request)
    except LoginAlreadyExistsError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "LOGIN_ALREADY_EXISTS",
                "message": "Login is already registered.",
            },
        ) from None


@router.post("/login", response_model=TokenResponse)
def login(
    request: LoginRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
    token_provider: Annotated[TokenProvider, Depends(get_token_provider)],
) -> TokenResponse:
    try:
        user = service.login(request)
    except InvalidCredentialsError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "INVALID_CREDENTIALS",
                "message": "Invalid login or password.",
            },
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    return TokenResponse(access_token=token_provider.issue(user.id))


@router.get("/me", response_model=UserResponse)
def read_current_user(
    user: Annotated[UserResponse, Depends(get_current_user)],
) -> UserResponse:
    return user
