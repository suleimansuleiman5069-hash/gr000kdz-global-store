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
