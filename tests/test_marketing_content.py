from app.modules.marketing.models import MarketingContentDraft
from app.modules.marketing.service import content_digest


def test_marketing_content_draft_is_registered_with_publish_state():
    assert MarketingContentDraft.__tablename__ == "marketing_content_drafts"
    status_constraint = next(
        item for item in MarketingContentDraft.__table__.constraints
        if item.name == "marketing_content_draft_status_ck"
    )
    assert "publish_unknown" in str(status_constraint.sqltext)


def test_content_digest_is_stable_and_content_specific():
    assert content_digest("GR000KdZ") == content_digest("GR000KdZ")
    assert content_digest("GR000KdZ") != content_digest("GR000KdZ Store")
