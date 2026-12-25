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
        raise LedgerBalanceError("a double-entry transaction requires at least two lines")

    for line in lines:
        if not line.account_code or not line.account_code.strip():
            raise LedgerBalanceError("account_code is required")
        if len(line.account_code) > 64:
            raise LedgerBalanceError("account_code cannot exceed 64 characters")
        if (
            isinstance(line.debit_minor, bool)
            or isinstance(line.credit_minor, bool)
            or not isinstance(line.debit_minor, int)
            or not isinstance(line.credit_minor, int)
        ):
            raise LedgerBalanceError("ledger amounts must be integer minor units")
        if line.debit_minor < 0 or line.credit_minor < 0:
            raise LedgerBalanceError("negative ledger amounts are forbidden")
        if (line.debit_minor > 0) == (line.credit_minor > 0):
            raise LedgerBalanceError("each ledger line must contain exactly one positive side")
        if (
            len(line.currency) != 3
            or not line.currency.isalpha()
            or line.currency != line.currency.upper()
        ):
            raise LedgerBalanceError("currency must be a three-letter uppercase code")

    if len({line.currency for line in lines}) != 1:
        raise LedgerBalanceError("all lines must use the same currency")

    debit = sum(line.debit_minor for line in lines)
    credit = sum(line.credit_minor for line in lines)
    if debit != credit:
        raise LedgerBalanceError(
            f"ledger transaction is unbalanced: debit={debit}, credit={credit}"
        )
    return uuid.uuid4()


def cents_from_decimal(value: Decimal) -> int:
    return int((value * 100).quantize(Decimal(1)))
