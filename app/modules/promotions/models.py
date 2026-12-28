"""Promo campaign, code and redemption persistence models."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class PromoCampaign(Base):
    __tablename__ = "promo_campaigns"
    __table_args__ = (
        CheckConstraint("status IN ('draft','active','paused','completed')", name="promo_campaign_status_ck"),
        CheckConstraint("starts_at < ends_at", name="promo_campaign_dates_ck"),
        Index("ix_promo_campaign_status_dates", "status", "starts_at", "ends_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft", server_default="draft")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PromoCode(Base):
    __tablename__ = "promo_codes"
    __table_args__ = (
        CheckConstraint("code ~ '^[A-Z0-9_-]{4,32}$'", name="promo_code_format_ck"),
        CheckConstraint("discount_type IN ('percent','fixed')", name="promo_discount_type_ck"),
        CheckConstraint(
            "(discount_type = 'percent' AND discount_value BETWEEN 1 AND 10000) OR "
            "(discount_type = 'fixed' AND discount_value > 0)",
            name="promo_discount_value_ck",
        ),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="promo_currency_ck"),
        CheckConstraint("min_order_minor >= 0", name="promo_min_order_ck"),
        CheckConstraint("max_discount_minor IS NULL OR max_discount_minor > 0", name="promo_max_discount_ck"),
        CheckConstraint("max_total_uses IS NULL OR max_total_uses > 0", name="promo_total_uses_ck"),
        CheckConstraint("max_uses_per_user > 0", name="promo_user_uses_ck"),
        CheckConstraint("starts_at < expires_at", name="promo_code_dates_ck"),
        CheckConstraint("status IN ('draft','active','paused','expired')", name="promo_code_status_ck"),
        Index("ix_promo_codes_status_expiry", "status", "expires_at"),
        Index("ix_promo_codes_campaign", "campaign_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("promo_campaigns.id", ondelete="SET NULL"))
    discount_type: Mapped[str] = mapped_column(String(8), nullable=False)
    discount_value: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="USD", server_default="USD")
    min_order_minor: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0, server_default="0")
    max_discount_minor: Mapped[int | None] = mapped_column(BigInteger)
    max_total_uses: Mapped[int | None] = mapped_column(Integer)
    max_uses_per_user: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft", server_default="draft")
    scope: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict, server_default="'{}'")
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("admin_users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class PromoRedemption(Base):
    __tablename__ = "promo_redemptions"
    __table_args__ = (
        UniqueConstraint("promo_code_id", "order_id", name="uq_promo_redemption_code_order"),
        CheckConstraint("status IN ('reserved','consumed','released','refunded')", name="promo_redemption_status_ck"),
        CheckConstraint("discount_minor >= 0", name="promo_redemption_discount_ck"),
        Index("ix_promo_redemptions_code_status", "promo_code_id", "status"),
        Index("ix_promo_redemptions_user_code_status", "telegram_id", "promo_code_id", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    promo_code_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("promo_codes.id", ondelete="RESTRICT"), nullable=False)
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("orders.id", ondelete="RESTRICT"), nullable=False)
    telegram_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("telegram_users.telegram_id", ondelete="RESTRICT"), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="reserved", server_default="reserved")
    discount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
