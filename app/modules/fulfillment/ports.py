"""Provider-neutral contracts for supplier fulfillment adapters.

Concrete providers must implement provider-side idempotency and return a
normalized result. Do not place credentials or provider-specific payloads here.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class SupplierSubmissionRequest:
    order_id: UUID
    supplier_offer_id: UUID
    supplier_offer_reference: str
    product_sku: str
    destination_country: str
    quantity: int = 1


@dataclass(frozen=True, slots=True)
class SupplierSubmissionResult:
    accepted: bool
    external_reference: str | None
    provider_status: str
    retryable: bool = False


class SupplierFulfillmentAdapter(Protocol):
    async def submit_order(
        self,
        request: SupplierSubmissionRequest,
        *,
        idempotency_key: str,
    ) -> SupplierSubmissionResult:
        """Submit one order; repeated keys must not create duplicate supplier orders."""
        ...


class SupplierAdapterNotConfigured(RuntimeError):
    """No approved supplier adapter is configured for this deployment."""
