import hashlib
from collections.abc import AsyncGenerator
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings


class Base(DeclarativeBase):
    pass


class _DBState:
    engine: AsyncEngine | None = None
    session_factory: async_sessionmaker[AsyncSession] | None = None


_state = _DBState()


def _async_database_url(value: str) -> str:
    if not value:
        raise RuntimeError("DATABASE_URL is required for database operations")
    if value.startswith("postgres://"):
        return value.replace("postgres://", "postgresql+asyncpg://", 1)
    if value.startswith("postgresql://"):
        return value.replace("postgresql://", "postgresql+asyncpg://", 1)
    if not value.startswith("postgresql+asyncpg://"):
        raise RuntimeError("DATABASE_URL must use PostgreSQL with asyncpg")
    return value


def get_engine() -> AsyncEngine:
    if _state.engine is None:
        database_url = _async_database_url(settings.database_url)
        parsed_url = make_url(database_url)
        connect_args = {"statement_cache_size": 0} if parsed_url.port == 6543 else {}
        _state.engine = create_async_engine(
            database_url,
            connect_args=connect_args,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=5,
        )
        _state.session_factory = async_sessionmaker(
            _state.engine, expire_on_commit=False, class_=AsyncSession
        )
    return _state.engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    if _state.session_factory is None:
        get_engine()
    factory = _state.session_factory
    if factory is None:
        raise RuntimeError("session factory failed to initialize")
    return factory


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    factory = get_session_factory()
    async with factory() as session:
        yield session


async def database_is_ready() -> bool:
    try:
        async with get_engine().connect() as connection:
            await connection.execute(text("SELECT 1"))
        return True
    except (OSError, SQLAlchemyError, RuntimeError):
        return False



async def database_schema_is_ready() -> bool:
    """Fail closed until Telegram, loyalty, and digital-delivery schema is present."""
    query = text(
        """
        WITH required_tables(table_name) AS (
          VALUES
            ('products'), ('orders'), ('digital_assets'), ('telegram_users'),
            ('referrals'), ('loyalty_ledger_entries'), ('reward_redemptions'),
            ('agent_applications'), ('digital_delivery_outbox'), ('loyalty_monthly_notices'), ('supplier_offers'), ('admin_roles'), ('admin_permissions'), ('admin_role_permissions'), ('admin_users'), ('admin_user_roles'), ('admin_user_permission_overrides'), ('admin_user_attributes'), ('admin_sessions'), ('admin_invitations'), ('admin_approval_requests'), ('admin_approval_votes'), ('admin_audit_logs'), ('admin_auth_attempts'), ('admin_telegram_updates'), ('promo_campaigns'), ('promo_codes'), ('promo_redemptions'), ('integration_providers'), ('integration_secrets'), ('integration_test_runs'), ('integration_provider_config_versions'), ('marketing_content_drafts'), ('support_tickets'), ('support_ticket_messages'), ('notification_deliveries')
        ),
        missing_tables AS (
          SELECT 1
          FROM required_tables r
          LEFT JOIN information_schema.tables t
            ON t.table_schema = 'public' AND t.table_name = r.table_name
          WHERE t.table_name IS NULL
        ),
        required_columns(table_name, column_name) AS (
          VALUES
            ('orders', 'telegram_id'),
            ('telegram_users', 'referral_code'),
            ('telegram_users', 'referred_by_telegram_id'),
            ('telegram_users', 'vip_level'),
            ('telegram_users', 'vip_expires_at'),
            ('telegram_users', 'agent_status'),
            ('telegram_users', 'account_status'),
            ('telegram_users', 'suspended_at'),
            ('telegram_users', 'suspended_by_admin_id'),
            ('telegram_users', 'suspension_reason'),
            ('loyalty_ledger_entries', 'cycle_month'),
            ('loyalty_monthly_notices', 'last_attempt_at'),
            ('digital_delivery_outbox', 'last_attempt_at'),
            ('admin_users', 'telegram_user_id'), ('admin_users', 'password_hash'),
            ('admin_users', 'mfa_secret_ciphertext'), ('admin_users', 'mfa_enabled'),
            ('admin_users', 'status'), ('admin_sessions', 'expires_at'),
            ('admin_approval_requests', 'required_approvals'), ('admin_approval_requests', 'payload_hash'),
            ('admin_approval_votes', 'approver_id'), ('admin_audit_logs', 'action_code'),
            ('admin_auth_attempts', 'locked_until'), ('admin_telegram_updates', 'update_id'), ('admin_user_attributes', 'attributes'), ('promo_codes', 'code'),
            ('promo_codes', 'expires_at'), ('promo_codes', 'max_total_uses'),
            ('promo_redemptions', 'idempotency_key'), ('promo_redemptions', 'status'), ('integration_providers', 'provider_code'),
            ('integration_secrets', 'ciphertext'), ('integration_secrets', 'updated_by'), ('integration_test_runs', 'status'), ('integration_provider_config_versions', 'config_hash'),
            ('integration_provider_config_versions', 'version'), ('marketing_content_drafts', 'status'), ('marketing_content_drafts', 'content_hash'), ('marketing_content_drafts', 'channel_username'), ('support_tickets', 'telegram_id'), ('support_tickets', 'status'), ('support_ticket_messages', 'ticket_id'), ('notification_deliveries', 'idempotency_key'), ('notification_deliveries', 'status')
        ),
        missing_columns AS (
          SELECT 1
          FROM required_columns r
          LEFT JOIN information_schema.columns c
            ON c.table_schema = 'public'
           AND c.table_name = r.table_name
           AND c.column_name = r.column_name
          WHERE c.column_name IS NULL
        ),
        missing_admin_permissions AS (
          SELECT 1
          WHERE (
            SELECT count(*) FROM public.admin_permissions
            WHERE code IN ('support.read', 'support.manage', 'notifications.read')
          ) <> 3
        ),
        missing_indexes AS (
          SELECT 1
          WHERE NOT EXISTS (
            SELECT 1 FROM pg_indexes
            WHERE schemaname = 'public'
              AND indexname = 'ix_loyalty_entries_cycle_month_telegram_id'
          )
        )
        SELECT
          current_user = 'gr000kdz_app'
          AND EXISTS (
            SELECT 1
            FROM pg_roles
            WHERE rolname = current_user
              AND rolcanlogin = true
              AND rolsuper = false
              AND rolcreatedb = false
              AND rolcreaterole = false
              AND rolinherit = false
              AND rolbypassrls = false
              AND rolreplication = false
          )
          AND NOT EXISTS (
            SELECT 1
            FROM pg_auth_members m
            JOIN pg_roles member_role ON member_role.oid = m.member
            WHERE member_role.rolname = current_user
          )
          AND NOT has_schema_privilege(current_user, 'public', 'CREATE')
          AND NOT EXISTS (
            SELECT 1
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public'
              AND c.relkind = 'r'
              AND c.relowner = (SELECT oid FROM pg_roles WHERE rolname = current_user)
          )
          AND NOT EXISTS (SELECT 1 FROM missing_tables)
          AND NOT EXISTS (SELECT 1 FROM missing_columns)
          AND NOT EXISTS (SELECT 1 FROM missing_indexes)
          AND NOT EXISTS (SELECT 1 FROM missing_admin_permissions)
          AND (
            SELECT count(*)
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public'
              AND c.relkind = 'r'
              AND c.relrowsecurity = true
              AND c.relname = ANY(ARRAY[
                'agent_applications', 'audit_events', 'digital_assets',
                'digital_delivery_outbox', 'idempotency_records', 'ledger_accounts',
                'ledger_entries', 'ledger_transactions', 'loyalty_ledger_entries',
                'loyalty_monthly_notices', 'orders', 'products', 'referrals',
                'reward_redemptions', 'suppliers', 'telegram_users', 'supplier_offers',
                'admin_roles', 'admin_permissions', 'admin_role_permissions', 'admin_users',
                'admin_user_roles', 'admin_user_permission_overrides', 'admin_user_attributes', 'admin_sessions',
                'admin_invitations', 'admin_approval_requests', 'admin_approval_votes',
                'admin_audit_logs', 'admin_auth_attempts', 'admin_telegram_updates',
                'integration_providers', 'integration_secrets', 'integration_test_runs',
                'integration_provider_config_versions',
                'promo_campaigns', 'promo_codes', 'promo_redemptions', 'marketing_content_drafts', 'support_tickets', 'support_ticket_messages', 'notification_deliveries'
              ])
          ) = 42
          AND (
            SELECT count(*)
            FROM pg_policies
            WHERE schemaname = 'public'
              AND 'gr000kdz_app' = ANY(roles)
          ) = 42
          AND EXISTS (
            SELECT 1
            FROM public.digital_assets a
            JOIN public.products p ON p.id = a.product_id
            WHERE p.metadata->>'fulfillment_mode' = 'internal_digital'
              AND a.quality_passed = true
              AND a.rights_cleared = true
              AND a.storage_path LIKE 'app/assets/digital/%'
          )
          AND NOT has_table_privilege(current_user, 'public.audit_events', 'UPDATE')
          AND NOT has_table_privilege(current_user, 'public.audit_events', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.ledger_accounts', 'UPDATE')
          AND NOT has_table_privilege(current_user, 'public.ledger_accounts', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.ledger_entries', 'UPDATE')
          AND NOT has_table_privilege(current_user, 'public.ledger_entries', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.ledger_transactions', 'UPDATE')
          AND NOT has_table_privilege(current_user, 'public.ledger_transactions', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.admin_audit_logs', 'UPDATE')
          AND NOT has_table_privilege(current_user, 'public.admin_audit_logs', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.admin_telegram_updates', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.integration_test_runs', 'UPDATE')
          AND NOT has_table_privilege(current_user, 'public.integration_test_runs', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.integration_provider_config_versions', 'UPDATE')
          AND NOT has_table_privilege(current_user, 'public.integration_provider_config_versions', 'DELETE')
          AND NOT has_table_privilege('anon', 'public.admin_users', 'SELECT')
          AND NOT has_table_privilege('authenticated', 'public.admin_users', 'SELECT')
          AND NOT has_table_privilege(current_user, 'public.promo_codes', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.promo_redemptions', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.loyalty_ledger_entries', 'UPDATE')
          AND NOT has_table_privilege(current_user, 'public.loyalty_ledger_entries', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.orders', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.products', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.digital_assets', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.digital_delivery_outbox', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.telegram_users', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.referrals', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.loyalty_ledger_entries', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.loyalty_monthly_notices', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.reward_redemptions', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.agent_applications', 'DELETE')
          AND NOT has_table_privilege(current_user, 'public.idempotency_records', 'DELETE')
          AND has_table_privilege(current_user, 'public.supplier_offers', 'SELECT')
          AND has_table_privilege(current_user, 'public.supplier_offers', 'INSERT')
          AND has_table_privilege(current_user, 'public.supplier_offers', 'UPDATE')
          AND NOT has_table_privilege(current_user, 'public.supplier_offers', 'DELETE')
          AS ready
        """
    )
    try:
        async with get_engine().connect() as connection:
            result = await connection.execute(query)
            if not bool(result.scalar()):
                return False

            assets = (await connection.execute(text(
                """
                SELECT p.sku, a.storage_path, a.quality_passed, a.rights_cleared, a.content_hash
                FROM public.products p
                LEFT JOIN public.digital_assets a ON a.product_id = p.id
                WHERE p.status = 'published'
                  AND p.metadata->>'fulfillment_mode' = 'internal_digital'
                ORDER BY p.sku
                """
            ))).all()
            if not assets:
                return False

            repository_root = Path(__file__).resolve().parents[2]
            for _sku, storage_path, quality_passed, rights_cleared, content_hash in assets:
                if (
                    not quality_passed
                    or not rights_cleared
                    or not isinstance(storage_path, str)
                    or not storage_path.startswith("app/assets/digital/")
                    or ".." in Path(storage_path).parts
                ):
                    return False
                asset_path = (repository_root / storage_path).resolve()
                if repository_root not in asset_path.parents or not asset_path.is_file():
                    return False
                asset_bytes = asset_path.read_bytes()
                if not asset_bytes:
                    return False
                actual_hash = hashlib.sha256(asset_bytes).hexdigest()
                if content_hash is not None and content_hash != actual_hash:
                    return False
            return True
    except (SQLAlchemyError, RuntimeError, OSError, ValueError):
        return False
