from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies import get_current_user, get_rate_service
from app.schemas.rates import RatesResponse
from app.services.rates import RateService


router = APIRouter(
    prefix="/rates",
    tags=["Rates"],
    dependencies=[Depends(get_current_user)],
    responses={
        401: {"description": "Authentication required"},
        404: {"description": "No rates published for the requested date"},
        503: {"description": "NBP is unavailable or returned invalid data"},
    },
)


@router.get("/current", response_model=RatesResponse)
def read_current_rates(
    service: Annotated[RateService, Depends(get_rate_service)],
) -> RatesResponse:
    return service.get_current()


@router.get("/history/{publication_date}", response_model=RatesResponse)
def read_historical_rates(
    publication_date: date,
    service: Annotated[RateService, Depends(get_rate_service)],
) -> RatesResponse:
    return service.get_historical(publication_date)
