import hashlib
import json

from app.schemas.deposit import DepositRequest
from app.schemas.exchange import ExchangeRequest


def deposit_fingerprint(request: DepositRequest) -> str:
    payload = {
        "type": "DEPOSIT",
        "currency": "PLN",
        "amount": format(request.amount, ".2f"),
    }
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def exchange_fingerprint(request: ExchangeRequest) -> str:
    payload = {
        "type": "BUY" if request.source_currency == "PLN" else "SELL",
        "source_currency": request.source_currency,
        "target_currency": request.target_currency,
        "source_amount": format(request.source_amount, ".2f"),
    }
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
