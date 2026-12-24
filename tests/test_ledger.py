import uuid

import pytest

from app.core.ledger import LedgerBalanceError, LedgerLine, balanced_transaction


def test_balanced_double_entry_uses_one_currency() -> None:
    transaction_id = balanced_transaction(
        [
            LedgerLine("cash", debit_minor=1000),
            LedgerLine("sales", credit_minor=1000),
        ]
    )
    assert isinstance(transaction_id, uuid.UUID)


def test_unbalanced_double_entry_is_rejected() -> None:
    with pytest.raises(LedgerBalanceError):
        balanced_transaction(
            [
                LedgerLine("cash", debit_minor=1000),
                LedgerLine("sales", credit_minor=900),
            ]
        )


@pytest.mark.parametrize(
    "lines",
    [
        [LedgerLine("cash", debit_minor=0), LedgerLine("sales", credit_minor=0)],
        [LedgerLine("cash", debit_minor=100, credit_minor=100), LedgerLine("sales", credit_minor=100)],
        [LedgerLine("", debit_minor=100), LedgerLine("sales", credit_minor=100)],
        [LedgerLine("cash", debit_minor=100, currency="usd"), LedgerLine("sales", credit_minor=100, currency="usd")],
        [LedgerLine("cash", debit_minor=100), LedgerLine("sales", credit_minor=100, currency="EUR")],
    ],
)
def test_invalid_journal_lines_are_rejected(lines: list[LedgerLine]) -> None:
    with pytest.raises(LedgerBalanceError):
        balanced_transaction(lines)


def test_single_line_is_not_double_entry() -> None:
    with pytest.raises(LedgerBalanceError):
        balanced_transaction([LedgerLine("cash", debit_minor=100)])
