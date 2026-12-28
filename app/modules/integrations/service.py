"""Provider registration, encrypted credentials and sandbox/health tests."""
# ruff: noqa: I001
from __future__ import annotations

import hashlib
import json
import re
from urllib.parse import urlparse
from uuid import UUID

import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.modules.admin.models import AdminAuditLog, AdminUser
from app.modules.integrations.models import (
    IntegrationProvider, IntegrationProviderConfigVersion, IntegrationSecret, IntegrationTestRun,
)


class ProviderError(ValueError):
    """Provider configuration or verification failed."""


NOWPAYMENTS_URLS = {
    "sandbox": "https://api-sandbox.nowpayments.io/v1",
    "production": "https://api.nowpayments.io/v1",
}
NOWPAYMENTS_CONFIG_KEYS = {
    "api_base_url",
    "ipn_callback_url",
    "payment_success_url",
    "payment_cancel_url",
}
SUPPORTED_ADAPTERS = {
    ("payment", "nowpayments"): "NOWPayments payment adapter",
    ("ai", "openai_compatible"): "OpenAI-compatible text generation adapter",
}
AI_CONFIG_KEYS = {"api_base_url", "model"}
AI_ALLOWED_HOSTS = {
    "api.openai.com",
    "api.groq.com",
    "api.deepseek.com",
    "openrouter.ai",
    "api.mistral.ai",
    "api.together.xyz",
    "api.fireworks.ai",
    "api.cerebras.ai",
    "api.perplexity.ai",
}



def _vault() -> Fernet:
    key = settings.provider_secret_encryption_key
    if not key:
        raise ProviderError("Provider Secret Vault is not configured.")
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        raise ProviderError("Provider Secret Vault key is invalid.") from None


def encrypt_provider_secret(value: str) -> str:
    if not isinstance(value, str) or not 8 <= len(value) <= 4096:
        raise ProviderError("Provider secret must contain 8–4096 characters.")
    return _vault().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_provider_secret(ciphertext: str) -> str:
    try:
        return _vault().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, UnicodeError):
        raise ProviderError("Provider secret could not be decrypted; verify the vault key version.") from None


def _validate_https_url(value: str, *, allowed_hosts: set[str] | None = None) -> str:
    parsed = urlparse(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or (allowed_hosts is not None and parsed.hostname not in allowed_hosts)
    ):
        raise ProviderError("Provider URL is not an approved HTTPS endpoint.")
    return value.rstrip("/")


def _validate_provider_config(adapter_code: str, environment: str, config: dict) -> dict:
    if adapter_code == "openai_compatible":
        if not isinstance(config, dict) or set(config) - AI_CONFIG_KEYS:
            raise ProviderError("Unsupported AI provider configuration key.")
        result = dict(config)
        api_base = result.get("api_base_url", "https://api.openai.com/v1")
        result["api_base_url"] = _validate_https_url(api_base, allowed_hosts=AI_ALLOWED_HOSTS)
        model = result.get("model", "gpt-4.1-mini")
        if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9._:/-]{1,128}", model) or ".." in model or model.startswith("/"):
            raise ProviderError("AI model identifier is invalid.")
        result["model"] = model
        return result
    if adapter_code != "nowpayments":
        raise ProviderError("No tested adapter is registered for this provider.")
    if not isinstance(config, dict) or set(config) - NOWPAYMENTS_CONFIG_KEYS:
        raise ProviderError("Unsupported provider configuration key.")
    result = dict(config)
    expected = NOWPAYMENTS_URLS[environment]
    public_base = (settings.public_api_base_url or "").rstrip("/")
    parsed_public_base = urlparse(public_base)
    if (
        parsed_public_base.scheme != "https"
        or not parsed_public_base.hostname
        or parsed_public_base.username
        or parsed_public_base.password
        or parsed_public_base.path not in ("", "/")
        or parsed_public_base.query
        or parsed_public_base.fragment
    ):
        raise ProviderError("PUBLIC_API_BASE_URL must be configured as a public HTTPS origin.")
    expected_callback = public_base + "/payments/ipn"
    api_base = result.get("api_base_url", expected)
    allowed_host = "api-sandbox.nowpayments.io" if environment == "sandbox" else "api.nowpayments.io"
    if api_base != expected:
        _validate_https_url(api_base, allowed_hosts={allowed_host})
        if api_base != expected:
            raise ProviderError("NOWPayments API base URL must match the selected environment.")
    result["api_base_url"] = expected
    callback = result.get("ipn_callback_url", expected_callback)
    if _validate_https_url(callback) != expected_callback:
        raise ProviderError("IPN callback must match the platform's own /payments/ipn endpoint.")
    result["ipn_callback_url"] = expected_callback
    for key in ("payment_success_url", "payment_cancel_url"):
        if result.get(key):
            result[key] = _validate_https_url(result[key])
    return result




def _provider_config_hash(config: dict) -> str:
    canonical = json.dumps(config, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def _record_provider_version(
    session: AsyncSession,
    *,
    provider: IntegrationProvider,
    changed_by: AdminUser,
    change_type: str,
) -> IntegrationProviderConfigVersion:
    version = IntegrationProviderConfigVersion(
        provider_id=provider.id,
        version=provider.config_version,
        config=dict(provider.config or {}),
        config_hash=_provider_config_hash(provider.config or {}),
        change_type=change_type,
        changed_by=changed_by.id,
    )
    session.add(version)
    await session.flush()
    return version


def _config_hash(provider: IntegrationProvider, secret_rows: list[IntegrationSecret]) -> str:
    secret_fingerprints = sorted(
        (row.secret_name, hashlib.sha256(row.ciphertext.encode("utf-8")).hexdigest())
        for row in secret_rows
    )
    material = json.dumps(
        {"provider": provider.provider_code, "adapter": provider.adapter_code,
         "environment": provider.environment, "config": provider.config,
         "secret_fingerprints": secret_fingerprints},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


async def create_provider(
    session: AsyncSession,
    *,
    provider_code: str,
    display_name: str,
    category: str,
    adapter_code: str,
    environment: str,
    created_by: AdminUser,
) -> IntegrationProvider:
    code = provider_code.strip().lower()
    if not re.fullmatch(r"[a-z0-9_-]{3,64}", code):
        raise ProviderError("Provider code must be 3–64 lowercase letters, numbers, underscore or hyphen.")
    if environment not in NOWPAYMENTS_URLS:
        raise ProviderError("Environment must be sandbox or production.")
    if (category, adapter_code) not in SUPPORTED_ADAPTERS:
        raise ProviderError("No compatible tested adapter is registered for this category.")
    if await session.scalar(
        select(IntegrationProvider.id).where(
            IntegrationProvider.provider_code == code,
            IntegrationProvider.environment == environment,
        )
    ):
        raise ProviderError("Provider already exists in this environment.")
    initial_config = (
        {"api_base_url": "https://api.openai.com/v1", "model": "gpt-4.1-mini"}
        if adapter_code == "openai_compatible"
        else {"api_base_url": NOWPAYMENTS_URLS[environment]}
    )
    provider_config = _validate_provider_config(adapter_code, environment, initial_config)
    record = IntegrationProvider(
        provider_code=code,
        display_name=display_name.strip()[:128],
        category=category,
        adapter_code=adapter_code,
        environment=environment,
        status="draft",
        config=provider_config,
        created_by=created_by.id,
        updated_by=created_by.id,
    )
    session.add(record)
    await session.flush()
    await _record_provider_version(
        session, provider=record, changed_by=created_by, change_type="provider_created"
    )
    session.add(AdminAuditLog(
        actor_id=created_by.id,
        action_code="integration.provider.created",
        resource_type="integration_provider",
        resource_id=f"{code}:{environment}",
        event_metadata={"category": category, "adapter_code": adapter_code, "environment": environment},
    ))
    await session.flush()
    return record


async def update_provider_config(
    session: AsyncSession,
    *,
    provider_code: str,
    environment: str,
    config: dict,
    updated_by: AdminUser,
) -> IntegrationProvider:
    provider = await session.scalar(
        select(IntegrationProvider).where(
            IntegrationProvider.provider_code == provider_code.lower(),
            IntegrationProvider.environment == environment,
        ).with_for_update()
    )
    if provider is None:
        raise ProviderError("Provider was not found.")
    provider.config = _validate_provider_config(provider.adapter_code, environment, config)
    provider.status = "draft"
    provider.updated_by = updated_by.id
    provider.config_version += 1
    await _record_provider_version(
        session, provider=provider, changed_by=updated_by, change_type="config_updated"
    )
    session.add(AdminAuditLog(
        actor_id=updated_by.id,
        action_code="integration.provider.config_updated",
        resource_type="integration_provider",
        resource_id=f"{provider.provider_code}:{environment}",
        event_metadata={"config_keys": sorted(provider.config)},
    ))
    await session.flush()
    return provider


async def upsert_provider_secret(
    session: AsyncSession,
    *,
    provider_code: str,
    environment: str,
    secret_name: str,
    secret_value: str,
    updated_by: AdminUser,
) -> IntegrationProvider:
    provider = await session.scalar(
        select(IntegrationProvider).where(
            IntegrationProvider.provider_code == provider_code.lower(),
            IntegrationProvider.environment == environment,
        ).with_for_update()
    )
    if provider is None:
        raise ProviderError("Provider was not found.")
    allowed_secret_names = (
        {"API_KEY", "IPN_SECRET"}
        if provider.adapter_code == "nowpayments"
        else {"API_KEY"} if provider.adapter_code == "openai_compatible" else set()
    )
    if secret_name not in allowed_secret_names:
        raise ProviderError("This adapter does not accept the requested secret name.")
    ciphertext = encrypt_provider_secret(secret_value)
    record = await session.scalar(
        select(IntegrationSecret).where(
            IntegrationSecret.provider_id == provider.id,
            IntegrationSecret.secret_name == secret_name,
        ).with_for_update()
    )
    if record is None:
        record = IntegrationSecret(
            provider_id=provider.id,
            secret_name=secret_name,
            ciphertext=ciphertext,
            created_by=updated_by.id,
            updated_by=updated_by.id,
        )
        session.add(record)
    else:
        record.ciphertext = ciphertext
        record.updated_by = updated_by.id
    provider.status = "draft"
    provider.updated_by = updated_by.id
    provider.config_version += 1
    await _record_provider_version(
        session, provider=provider, changed_by=updated_by, change_type="secret_rotated"
    )
    session.add(AdminAuditLog(
        actor_id=updated_by.id,
        action_code="integration.secret.rotated",
        resource_type="integration_provider",
        resource_id=f"{provider.provider_code}:{environment}",
        event_metadata={"secret_name": secret_name},
    ))
    await session.flush()
    return provider


async def get_provider_secret(
    session: AsyncSession, *, provider_id: UUID, secret_name: str
) -> str | None:
    row = await session.scalar(
        select(IntegrationSecret).where(
            IntegrationSecret.provider_id == provider_id,
            IntegrationSecret.secret_name == secret_name,
        )
    )
    return decrypt_provider_secret(row.ciphertext) if row else None


async def list_providers(session: AsyncSession) -> list[IntegrationProvider]:
    return list((await session.scalars(
        select(IntegrationProvider).order_by(
            IntegrationProvider.provider_code, IntegrationProvider.environment
        )
    )).all())


async def test_provider_connection(
    session: AsyncSession,
    *,
    provider_code: str,
    environment: str,
    executed_by: AdminUser,
) -> IntegrationTestRun:
    provider = await session.scalar(
        select(IntegrationProvider).where(
            IntegrationProvider.provider_code == provider_code.lower(),
            IntegrationProvider.environment == environment,
        ).with_for_update()
    )
    if provider is None:
        raise ProviderError("Provider was not found.")
    if provider.adapter_code not in {"nowpayments", "openai_compatible"}:
        raise ProviderError("No connection test is registered for this adapter.")
    secrets_rows = list((await session.scalars(
        select(IntegrationSecret).where(IntegrationSecret.provider_id == provider.id)
    )).all())
    secret_map = {row.secret_name: row for row in secrets_rows}
    api_key_row = secret_map.get("API_KEY")
    ipn_secret_row = secret_map.get("IPN_SECRET")
    passed = False
    details: dict = {"adapter": provider.adapter_code, "environment": environment}
    config_hash = _config_hash(provider, secrets_rows)
    if not api_key_row:
        details["reason"] = "required_credentials_missing"
    elif provider.adapter_code == "openai_compatible":
        api_key = decrypt_provider_secret(api_key_row.ciphertext)
        validated_config = _validate_provider_config(provider.adapter_code, environment, provider.config)
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                response = await client.get(
                    f"{validated_config['api_base_url']}/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                response.raise_for_status()
                payload = response.json()
                models = payload.get("data") if isinstance(payload, dict) else None
                if not isinstance(models, list) or not models:
                    raise ProviderError("AI provider returned an empty or invalid models response.")
                available_models = {
                    item.get("id")
                    for item in models
                    if isinstance(item, dict) and isinstance(item.get("id"), str)
                }
                if validated_config["model"] not in available_models:
                    raise ProviderError("The configured AI model is not available to this API key.")
                details.update({
                    "models_endpoint": "passed",
                    "model_count": len(available_models),
                    "configured_model": validated_config["model"],
                    "configured_model_available": True,
                    "credentials_present": True,
                })
                passed = True
        except (httpx.HTTPError, ValueError, TypeError, ProviderError):
            details["reason"] = "provider_connection_or_response_failed"
    elif not ipn_secret_row:
        details["reason"] = "required_credentials_missing"
    elif not provider.config.get("ipn_callback_url"):
        details["reason"] = "https_ipn_callback_url_missing"
    else:
        api_key = decrypt_provider_secret(api_key_row.ciphertext)
        ipn_secret = decrypt_provider_secret(ipn_secret_row.ciphertext)
        if not ipn_secret:
            raise ProviderError("IPN secret is empty.")
        validated_config = _validate_provider_config(provider.adapter_code, environment, provider.config)
        api_base = validated_config["api_base_url"]
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                status_response = await client.get(f"{api_base}/status")
                currencies_response = await client.get(
                    f"{api_base}/currencies", headers={"x-api-key": api_key}
                )
                status_response.raise_for_status()
                currencies_response.raise_for_status()
                currencies_data = currencies_response.json()
                currencies = currencies_data.get("currencies") if isinstance(currencies_data, dict) else None
                if not isinstance(currencies, list) or not currencies:
                    raise ProviderError("Provider returned an invalid currencies response.")
                details.update({
                    "status_endpoint": "passed",
                    "currency_endpoint": "passed",
                    "currency_count": len(currencies),
                    "credentials_present": True,
                })
                if environment == "sandbox":
                    sandbox_invoice = await client.post(
                        f"{api_base}/invoice",
                        headers={"x-api-key": api_key, "Content-Type": "application/json"},
                        json={
                            "price_amount": 1.00,
                            "price_currency": "usd",
                            "ipn_callback_url": validated_config["ipn_callback_url"],
                            "order_id": f"gr000kdz-sandbox-test-{provider.id}",
                            "order_description": "GR000KdZ provider connectivity test",
                        },
                    )
                    sandbox_invoice.raise_for_status()
                    invoice_data = sandbox_invoice.json()
                    if not isinstance(invoice_data, dict) or not invoice_data.get("invoice_url"):
                        raise ProviderError("Sandbox did not return an invoice URL.")
                    details["sandbox_invoice_test"] = "passed"
                    details["sandbox_invoice_created"] = True
            passed = True
        except (httpx.HTTPError, ValueError, TypeError, ProviderError):
            details["reason"] = "provider_connection_or_response_failed"
    run = IntegrationTestRun(
        provider_id=provider.id,
        test_code=(
            "openai_compatible.models_read_only"
            if provider.adapter_code == "openai_compatible"
            else "nowpayments.sandbox_invoice" if environment == "sandbox"
            else "nowpayments.production_read_only"
        ),
        status="passed" if passed else "failed",
        config_hash=config_hash,
        details=details,
        executed_by=executed_by.id,
    )
    session.add(run)
    provider.status = "tested" if passed else "draft"
    provider.updated_by = executed_by.id
    session.add(AdminAuditLog(
        actor_id=executed_by.id,
        action_code="integration.provider.tested",
        resource_type="integration_provider",
        resource_id=f"{provider.provider_code}:{environment}",
        event_metadata={"test_run_id": str(run.id), "status": run.status, "test_code": run.test_code},
    ))
    await session.flush()
    return run


async def activate_provider(
    session: AsyncSession, *, provider_id: UUID, activated_by: AdminUser
) -> IntegrationProvider:
    provider = await session.scalar(
        select(IntegrationProvider).where(IntegrationProvider.id == provider_id).with_for_update()
    )
    if provider is None or provider.status != "tested":
        raise ProviderError("Provider must pass a connection test before activation.")
    secrets_rows = list((await session.scalars(
        select(IntegrationSecret).where(IntegrationSecret.provider_id == provider.id)
    )).all())
    latest_test = await session.scalar(
        select(IntegrationTestRun).where(
            IntegrationTestRun.provider_id == provider.id,
            IntegrationTestRun.status == "passed",
        ).order_by(desc(IntegrationTestRun.created_at)).limit(1)
    )
    if latest_test is None or latest_test.config_hash != _config_hash(provider, secrets_rows):
        raise ProviderError("Provider configuration or credentials changed after the last successful test.")
    if provider.adapter_code == "openai_compatible":
        if "API_KEY" not in {row.secret_name for row in secrets_rows}:
            raise ProviderError("API_KEY must be configured for the AI provider.")
        _validate_provider_config(provider.adapter_code, provider.environment, provider.config)
    elif provider.adapter_code == "nowpayments":
        required = {"API_KEY", "IPN_SECRET"}
        if not required.issubset({row.secret_name for row in secrets_rows}):
            raise ProviderError("API_KEY and IPN_SECRET must both be configured.")
        if not provider.config.get("ipn_callback_url"):
            raise ProviderError("A public HTTPS IPN callback URL must be configured.")
        _validate_https_url(provider.config["ipn_callback_url"])
    provider.status = "active"
    provider.updated_by = activated_by.id
    session.add(AdminAuditLog(
        actor_id=activated_by.id,
        action_code="integration.provider.activated",
        resource_type="integration_provider",
        resource_id=f"{provider.provider_code}:{provider.environment}",
        event_metadata={"environment": provider.environment, "adapter_code": provider.adapter_code},
    ))
    await session.flush()
    return provider


async def get_active_nowpayments_runtime(session: AsyncSession) -> dict | None:
    provider = await session.scalar(
        select(IntegrationProvider).where(
            IntegrationProvider.provider_code == "nowpayments",
            IntegrationProvider.environment == "production",
            IntegrationProvider.status == "active",
        )
    )
    if provider is None:
        return None
    api_key = await get_provider_secret(session, provider_id=provider.id, secret_name="API_KEY")
    ipn_secret = await get_provider_secret(session, provider_id=provider.id, secret_name="IPN_SECRET")
    if not api_key or not ipn_secret:
        raise ProviderError("Active NOWPayments provider is missing required credentials.")
    config = _validate_provider_config(provider.adapter_code, "production", provider.config)
    callback = config.get("ipn_callback_url")
    if not callback:
        raise ProviderError("Active NOWPayments provider has no IPN callback URL.")
    _validate_https_url(callback)
    return {
        "api_base_url": config["api_base_url"],
        "api_key": api_key,
        "ipn_secret": ipn_secret,
        "ipn_callback_url": config.get("ipn_callback_url"),
        "payment_success_url": config.get("payment_success_url"),
        "payment_cancel_url": config.get("payment_cancel_url"),
    }


async def disable_provider(
    session: AsyncSession, *, provider_code: str, environment: str, disabled_by: AdminUser
) -> IntegrationProvider:
    provider = await session.scalar(
        select(IntegrationProvider).where(
            IntegrationProvider.provider_code == provider_code.lower(),
            IntegrationProvider.environment == environment,
        ).with_for_update()
    )
    if provider is None:
        raise ProviderError("Provider was not found.")
    provider.status = "disabled"
    provider.updated_by = disabled_by.id
    session.add(AdminAuditLog(
        actor_id=disabled_by.id,
        action_code="integration.provider.disabled",
        resource_type="integration_provider",
        resource_id=f"{provider.provider_code}:{environment}",
        event_metadata={"environment": environment},
    ))
    await session.flush()
    return provider


async def get_provider_config_history(
    session: AsyncSession, *, provider_code: str, environment: str, limit: int = 10
) -> list[IntegrationProviderConfigVersion]:
    provider = await session.scalar(
        select(IntegrationProvider).where(
            IntegrationProvider.provider_code == provider_code.lower(),
            IntegrationProvider.environment == environment,
        )
    )
    if provider is None:
        raise ProviderError("Provider was not found.")
    return list((await session.scalars(
        select(IntegrationProviderConfigVersion)
        .where(IntegrationProviderConfigVersion.provider_id == provider.id)
        .order_by(IntegrationProviderConfigVersion.version.desc())
        .limit(max(1, min(limit, 25)))
    )).all())


async def rollback_provider_config(
    session: AsyncSession,
    *,
    provider_code: str,
    environment: str,
    target_version: int,
    updated_by: AdminUser,
) -> IntegrationProvider:
    provider = await session.scalar(
        select(IntegrationProvider).where(
            IntegrationProvider.provider_code == provider_code.lower(),
            IntegrationProvider.environment == environment,
        ).with_for_update()
    )
    if provider is None:
        raise ProviderError("Provider was not found.")
    version = await session.scalar(
        select(IntegrationProviderConfigVersion).where(
            IntegrationProviderConfigVersion.provider_id == provider.id,
            IntegrationProviderConfigVersion.version == target_version,
        )
    )
    if version is None:
        raise ProviderError("Provider configuration version was not found.")
    if _provider_config_hash(version.config) != version.config_hash:
        raise ProviderError("Stored provider configuration history failed integrity verification.")
    provider.config = _validate_provider_config(
        provider.adapter_code, environment, dict(version.config)
    )
    provider.config_version += 1
    provider.status = "draft"
    provider.updated_by = updated_by.id
    await _record_provider_version(
        session, provider=provider, changed_by=updated_by, change_type="rollback"
    )
    session.add(AdminAuditLog(
        actor_id=updated_by.id,
        action_code="integration.provider.config_rolled_back",
        resource_type="integration_provider",
        resource_id=f"{provider.provider_code}:{environment}",
        event_metadata={"restored_from_version": target_version, "new_version": provider.config_version},
    ))
    await session.flush()
    return provider
