import json
from datetime import date
from decimal import Decimal
from typing import Literal, Protocol

import httpx
from pydantic import BaseModel, Field, ValidationError

from app.core.exceptions import (
    ExternalDataUnavailableError,
    RateNotFoundError,
)
from app.schemas.rates import CurrencyRate, RatesResponse


class RateProvider(Protocol):
    def get_current(self) -> RatesResponse:
        ...

    def get_historical(self, publication_date: date) -> RatesResponse:
        ...


class _NbpCurrencyRate(CurrencyRate):
    currency: str = Field(alias="code", pattern=r"^[A-Z]{3}$")


class _NbpTable(BaseModel):
    table: Literal["C"]
    number: str = Field(alias="no", min_length=1)
    effective_date: date = Field(alias="effectiveDate")
    rates: list[_NbpCurrencyRate] = Field(min_length=1)


class NbpClient:
    def __init__(self, client: httpx.Client) -> None:
        self._client = client

    def get_current(self) -> RatesResponse:
        return self._get_table()

    def get_historical(self, publication_date: date) -> RatesResponse:
        return self._get_table(publication_date)

    def _get_table(
        self,
        publication_date: date | None = None,
    ) -> RatesResponse:
        url = "https://api.nbp.pl/api/exchangerates/tables/c/"
        if publication_date is not None:
            url += f"{publication_date.isoformat()}/"

        try:
            response = self._client.get(
                url,
                headers={"Accept": "application/json"},
                timeout=5.0,
            )
        except httpx.RequestError:
            raise ExternalDataUnavailableError() from None

        if response.status_code == 404:
            raise RateNotFoundError()

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError:
            raise ExternalDataUnavailableError() from None

        try:
            payload = json.loads(response.content, parse_float=Decimal)
            if not isinstance(payload, list) or len(payload) != 1:
                raise ValueError("Expected exactly one NBP table.")

            table = _NbpTable.model_validate(payload[0])

            if (
                publication_date is not None
                and table.effective_date != publication_date
            ):
                raise ValueError("Unexpected publication date.")

            currencies = [rate.currency for rate in table.rates]
            if len(currencies) != len(set(currencies)):
                raise ValueError("Duplicate currency codes.")

            return RatesResponse(
                table_number=table.number,
                effective_date=table.effective_date,
                rates=[
                    CurrencyRate(
                        currency=rate.currency,
                        bid=rate.bid,
                        ask=rate.ask,
                    )
                    for rate in table.rates
                ],
            )
        except (ValueError, ValidationError):
            raise ExternalDataUnavailableError() from None
