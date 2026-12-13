from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.core.exceptions import InvalidRateDateError
from app.integrations.nbp import RateProvider
from app.schemas.rates import RatesResponse


FIRST_SUPPORTED_DATE = date(2002, 1, 2)
WARSAW = ZoneInfo("Europe/Warsaw")


class RateService:
    def __init__(self, provider: RateProvider) -> None:
        self._provider = provider

    def get_current(self) -> RatesResponse:
        return self._provider.get_current()

    def get_historical(self, publication_date: date) -> RatesResponse:
        today = datetime.now(WARSAW).date()

        if not FIRST_SUPPORTED_DATE <= publication_date <= today:
            raise InvalidRateDateError()

        return self._provider.get_historical(publication_date)
