import re
import uuid
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP


class LedgerBalanceError(ValueError):
    pass


@dataclass(frozen=True)
class LedgerLine:
    account_code: str
    debit_minor: int = 0
    credit_minor: int = 0
    currency: str = "USD"


def balanced_transaction(lines: list[LedgerLine]) -> uuid.UUID:
    if len(lines) < 2:
        raise LedgerBalanceError("a double-entry transaction requires at least two lines")
    if any(not line.account_code or not line.account_code.strip() for line in lines):
        raise LedgerBalanceError("account_code is required")
    if any(
        not isinstance(line.debit_minor, int)
        or not isinstance(line.credit_minor, int)
        or line.debit_minor < 0
        or line.credit_minor < 0
        for line in lines
    ):
        raise LedgerBalanceError("ledger amounts must be non-negative integer minor units")
    if any(
        (line.debit_minor > 0) == (line.credit_minor > 0)
        for line in lines
    ):
        raise LedgerBalanceError("each line must contain exactly one positive debit or credit")
    if any(not re.fullmatch(r"[A-Z]{3}", line.currency) for line in lines):
        raise LedgerBalanceError("currency must be an uppercase ISO 4217 code")
    if len({line.currency for line in lines}) != 1:
        raise LedgerBalanceError("all lines must use the same currency")

    debit = sum(line.debit_minor for line in lines)
    credit = sum(line.credit_minor for line in lines)
    if debit <= 0 or debit != credit:
        raise LedgerBalanceError("ledger transaction must have equal positive debit and credit totals")
    return uuid.uuid4()


def cents_from_decimal(value: Decimal) -> int:
    return int((value * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
