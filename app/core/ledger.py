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
    if not lines:
        raise LedgerBalanceError("ledger transaction cannot be empty")
    if any(line.debit_minor < 0 or line.credit_minor < 0 for line in lines):
        raise LedgerBalanceError("negative ledger amounts are forbidden")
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
