import hashlib
import json

from app.schemas.deposit import DepositRequest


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