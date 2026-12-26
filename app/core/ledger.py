import re
import uuid
from dataclasses import dataclass
from decimal import Decimal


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
        raise LedgerBalanceError("ledger transaction requires at least two lines")

    for line in lines:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9:_-]{1,63}", line.account_code):
            raise LedgerBalanceError("invalid ledger account code")
        if line.debit_minor < 0 or line.credit_minor < 0:
            raise LedgerBalanceError("negative ledger amounts are forbidden")
        if (line.debit_minor > 0) == (line.credit_minor > 0):
            raise LedgerBalanceError("each ledger line must contain exactly one positive side")
        if not re.fullmatch(r"[A-Z]{3}", line.currency):
            raise LedgerBalanceError("currency must be a three-letter uppercase code")

    if len({line.currency for line in lines}) != 1:
        raise LedgerBalanceError("all lines must use the same currency")

    debit = sum(line.debit_minor for line in lines)
    credit = sum(line.credit_minor for line in lines)
    if debit <= 0 or debit != credit:
        raise LedgerBalanceError(
            f"ledger transaction is unbalanced: debit={debit}, credit={credit}"
        )
    return uuid.uuid4()


def cents_from_decimal(value: Decimal) -> int:
    return int((value * 100).quantize(Decimal(1)))
