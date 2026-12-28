import pytest

from app.modules.admin.approvals import ApprovalError, approval_payload_hash


def test_approval_payload_hash_is_canonical():
    assert approval_payload_hash({"b": 2, "a": 1}) == approval_payload_hash({"a": 1, "b": 2})


def test_approval_payload_rejects_secret_material_recursively():
    with pytest.raises(ApprovalError):
        approval_payload_hash({"provider": {"api_key": "must-not-be-stored"}})
    with pytest.raises(ApprovalError):
        approval_payload_hash({"nested": [{"webhook_secret": "must-not-be-stored"}]})
