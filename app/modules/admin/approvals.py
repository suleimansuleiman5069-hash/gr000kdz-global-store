"""Two-person approval workflow with immutable request payloads."""
# ruff: noqa: I001
from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.admin.models import AdminApprovalRequest, AdminApprovalVote, AdminAuditLog, AdminUser
from app.modules.admin.service import has_admin_permission
from app.modules.integrations.models import IntegrationProvider
from app.modules.marketing.models import MarketingContentDraft
from app.modules.integrations.service import activate_provider, rollback_provider_config
from app.modules.promotions.models import PromoCode, PromoRedemption


SENSITIVE_PAYLOAD_KEYS = {
    "secret", "token", "password", "private_key", "api_key", "credential",
    "authorization", "webhook_secret", "mfa_secret",
}
SUPPORTED_ACTIONS = {"promo.activate", "provider.activate", "provider.rollback", "channel.approve"}


class ApprovalError(ValueError):
    """Approval request cannot be created, decided or executed."""


def _assert_payload_has_no_secrets(value: object, path: str = "payload") -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = str(key).lower().replace("-", "_")
            if any(term in normalized for term in SENSITIVE_PAYLOAD_KEYS):
                raise ApprovalError(f"Sensitive material is forbidden in approval payload: {path}.{key}")
            _assert_payload_has_no_secrets(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _assert_payload_has_no_secrets(child, f"{path}[{index}]")


def approval_payload_hash(payload: dict) -> str:
    _assert_payload_has_no_secrets(payload)
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def create_approval_request(
    session: AsyncSession,
    *,
    requester: AdminUser,
    action_code: str,
    resource_type: str,
    resource_id: str | None,
    payload: dict,
    required_approvals: int = 2,
    expires_in_hours: int = 24,
) -> AdminApprovalRequest:
    if action_code not in SUPPORTED_ACTIONS:
        raise ApprovalError("Unsupported approval action.")
    if required_approvals != 2:
        raise ApprovalError("Critical administrative actions require two distinct approvers.")
    if not 1 <= expires_in_hours <= 72:
        raise ApprovalError("Approval expiry must be between 1 and 72 hours.")
    payload_hash = approval_payload_hash(payload)
    record = AdminApprovalRequest(
        action_code=action_code,
        resource_type=resource_type,
        resource_id=resource_id,
        payload=payload,
        payload_hash=payload_hash,
        requested_by=requester.id,
        required_approvals=2,
        status="pending",
        expires_at=datetime.now(UTC) + timedelta(hours=expires_in_hours),
    )
    session.add(record)
    await session.flush()
    session.add(AdminAuditLog(
        actor_id=requester.id,
        action_code="admin.approval.requested",
        resource_type=resource_type,
        resource_id=resource_id,
        event_metadata={"approval_request_id": str(record.id), "action_code": action_code},
    ))
    return record


async def cast_approval_vote(
    session: AsyncSession,
    *,
    request_id: UUID,
    approver: AdminUser,
    decision: str,
    reason: str | None = None,
) -> AdminApprovalRequest:
    if decision not in {"approve", "reject"}:
        raise ApprovalError("Decision must be approve or reject.")
    request = await session.scalar(
        select(AdminApprovalRequest).where(AdminApprovalRequest.id == request_id).with_for_update()
    )
    if request is None:
        raise ApprovalError("Approval request was not found.")
    now = datetime.now(UTC)
    if request.status != "pending":
        raise ApprovalError("Approval request is no longer pending.")
    if request.expires_at <= now:
        request.status = "expired"
        await session.flush()
        return request
    if request.requested_by == approver.id:
        raise ApprovalError("The requester cannot approve their own request.")
    approval_context = {
        "requester_id": str(request.requested_by),
        "resource_type": request.resource_type,
        "environment": "production",
        "amount_minor": request.payload.get("amount_minor"),
        "country": request.payload.get("country"),
    }
    if not await has_admin_permission(
        session, approver.id, "approvals.decide", context=approval_context
    ):
        raise ApprovalError("You do not have approval authority for this resource or scope.")
    existing = await session.scalar(
        select(AdminApprovalVote.id).where(
            AdminApprovalVote.request_id == request.id,
            AdminApprovalVote.approver_id == approver.id,
        )
    )
    if existing:
        raise ApprovalError("This administrator has already voted on this request.")
    session.add(AdminApprovalVote(
        request_id=request.id,
        approver_id=approver.id,
        decision=decision,
        reason=(reason or "")[:1000] or None,
    ))
    await session.flush()
    if decision == "reject":
        request.status = "rejected"
    else:
        approvals = await session.scalar(
            select(func.count()).select_from(AdminApprovalVote).where(
                AdminApprovalVote.request_id == request.id,
                AdminApprovalVote.decision == "approve",
            )
        ) or 0
        if approvals >= request.required_approvals:
            request.status = "approved"
    session.add(AdminAuditLog(
        actor_id=approver.id,
        action_code=f"admin.approval.{decision}",
        resource_type=request.resource_type,
        resource_id=request.resource_id,
        event_metadata={"approval_request_id": str(request.id)},
    ))
    await session.flush()
    return request


async def execute_approved_request(
    session: AsyncSession, *, request_id: UUID, executor: AdminUser
) -> AdminApprovalRequest:
    if not await has_admin_permission(
        session,
        executor.id,
        "approvals.execute",
        context={"environment": "production"},
    ):
        raise ApprovalError("You do not have authority to execute approved actions.")
    request = await session.scalar(
        select(AdminApprovalRequest).where(AdminApprovalRequest.id == request_id).with_for_update()
    )
    if request is None:
        raise ApprovalError("Approval request was not found.")
    if request.status == "executed":
        return request
    if request.status != "approved":
        raise ApprovalError("The request has not received both approvals.")
    if approval_payload_hash(request.payload) != request.payload_hash:
        raise ApprovalError("Approval payload integrity check failed.")
    approved_votes = await session.scalar(
        select(func.count()).select_from(AdminApprovalVote).where(
            AdminApprovalVote.request_id == request.id,
            AdminApprovalVote.decision == "approve",
            AdminApprovalVote.approver_id != request.requested_by,
        )
    ) or 0
    if approved_votes < request.required_approvals:
        raise ApprovalError("Two independent approvals are required before execution.")
    if request.action_code == "promo.activate":
        code_id = request.payload.get("promo_code_id")
        try:
            promo_id = UUID(str(code_id))
        except (TypeError, ValueError):
            raise ApprovalError("Invalid promo code reference in approval payload.") from None
        promo = await session.scalar(
            select(PromoCode).where(PromoCode.id == promo_id).with_for_update()
        )
        if promo is None or promo.expires_at <= datetime.now(UTC):
            raise ApprovalError("Promo code is missing or expired.")
        if request.resource_id != promo.code:
            raise ApprovalError("Approval resource does not match the promo code.")
        if promo.max_total_uses is not None:
            uses = await session.scalar(
                select(func.count()).select_from(PromoRedemption).where(
                    PromoRedemption.promo_code_id == promo.id,
                    PromoRedemption.status.in_(("reserved", "consumed")),
                )
            ) or 0
            if uses >= promo.max_total_uses:
                raise ApprovalError("Promo usage limit has already been reached.")
        if promo.campaign_id:
            from app.modules.promotions.models import PromoCampaign
            campaign = await session.get(PromoCampaign, promo.campaign_id)
            now = datetime.now(UTC)
            if campaign is None or campaign.status != "active" or campaign.starts_at > now or campaign.ends_at <= now:
                raise ApprovalError("The promo campaign is not active.")
        promo.status = "active"
    elif request.action_code == "provider.activate":
        provider_id = request.payload.get("provider_id")
        try:
            integration_id = UUID(str(provider_id))
        except (TypeError, ValueError):
            raise ApprovalError("Invalid provider reference in approval payload.") from None
        provider = await session.get(IntegrationProvider, integration_id)
        if provider is None:
            raise ApprovalError("Integration provider was not found.")
        expected_resource = f"{provider.provider_code}:{provider.environment}"
        if request.resource_id != expected_resource:
            raise ApprovalError("Approval resource does not match the integration provider.")
        await activate_provider(session, provider_id=integration_id, activated_by=executor)
    elif request.action_code == "channel.approve":
        try:
            draft_id = UUID(str(request.payload.get("draft_id")))
        except (TypeError, ValueError):
            raise ApprovalError("Invalid channel draft reference.") from None
        draft = await session.scalar(
            select(MarketingContentDraft)
            .where(MarketingContentDraft.id == draft_id)
            .with_for_update()
        )
        if draft is None or draft.status != "draft":
            raise ApprovalError("Channel draft is missing or no longer awaiting approval.")
        if request.resource_id != str(draft.id):
            raise ApprovalError("Approval resource does not match the channel draft.")
        if request.payload.get("content_hash") != draft.content_hash:
            raise ApprovalError("Channel draft content changed after the approval request.")
        if request.payload.get("channel_username") != draft.channel_username:
            raise ApprovalError("Approval destination does not match the saved channel.")
        draft.status = "approved"
        draft.approval_request_id = request.id
        draft.approved_at = datetime.now(UTC)
        session.add(AdminAuditLog(
            actor_id=executor.id,
            action_code="marketing.content.approved",
            resource_type="marketing_content_draft",
            resource_id=str(draft.id),
            event_metadata={"approval_request_id": str(request.id), "content_hash": draft.content_hash},
        ))
    elif request.action_code == "provider.rollback":
        provider_id = request.payload.get("provider_id")
        target_version = request.payload.get("target_version")
        try:
            integration_id = UUID(str(provider_id))
            target_version = int(target_version)
        except (TypeError, ValueError):
            raise ApprovalError("Invalid provider rollback reference.") from None
        provider = await session.get(IntegrationProvider, integration_id)
        if provider is None:
            raise ApprovalError("Integration provider was not found.")
        expected_resource = f"{provider.provider_code}:{provider.environment}"
        if request.resource_id != expected_resource:
            raise ApprovalError("Approval resource does not match the integration provider.")
        await rollback_provider_config(
            session,
            provider_code=provider.provider_code,
            environment=provider.environment,
            target_version=target_version,
            updated_by=executor,
        )
    else:
        raise ApprovalError("No execution handler is registered for this action.")
    request.status = "executed"
    request.executed_at = datetime.now(UTC)
    session.add(AdminAuditLog(
        actor_id=executor.id,
        action_code="admin.approval.executed",
        resource_type=request.resource_type,
        resource_id=request.resource_id,
        event_metadata={"approval_request_id": str(request.id), "action_code": request.action_code},
    ))
    await session.flush()
    return request
