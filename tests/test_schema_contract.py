from sqlalchemy import CheckConstraint

from app.core.models import Base, DigitalAsset, Order, Product, Supplier, SupplierOffer


def test_core_marketplace_models_are_registered_for_migrations() -> None:
    expected = {
        "products",
        "suppliers",
        "orders",
        "digital_assets",
        "supplier_offers",
        "telegram_users",
    }
    assert expected.issubset(Base.metadata.tables)


def test_orders_and_assets_have_database_level_product_integrity() -> None:
    order_product_fks = {
        fk.target_fullname for fk in Order.__table__.c.product_sku.foreign_keys
    }
    asset_product_fks = {
        fk.target_fullname for fk in DigitalAsset.__table__.c.product_id.foreign_keys
    }
    offer_product_fks = {
        fk.target_fullname for fk in SupplierOffer.__table__.c.product_id.foreign_keys
    }
    offer_supplier_fks = {
        fk.target_fullname for fk in SupplierOffer.__table__.c.supplier_id.foreign_keys
    }
    assert "products.sku" in order_product_fks
    assert "products.id" in asset_product_fks
    assert "products.id" in offer_product_fks
    assert "suppliers.id" in offer_supplier_fks


def test_orders_link_to_minimal_telegram_identity() -> None:
    telegram_column = Order.__table__.c.telegram_id
    assert telegram_column.nullable is True
    assert {
        fk.target_fullname for fk in telegram_column.foreign_keys
    } == {"telegram_users.telegram_id"}
    indexes = {index.name for index in Order.__table__.indexes}
    assert "ix_orders_telegram_id_created_at" in indexes


def test_new_suppliers_default_to_inactive() -> None:
    assert Supplier.__table__.c.active.default.arg is False


def test_product_and_supplier_models_are_present() -> None:
    assert Product.__tablename__ == "products"
    assert Supplier.__tablename__ == "suppliers"


def test_product_type_constraint_supports_the_global_catalog_taxonomy() -> None:
    constraint = next(
        item for item in Product.__table__.constraints
        if isinstance(item, CheckConstraint) and item.name == "products_type_ck"
    )
    definition = str(constraint.sqltext)
    assert "telegram_account" in definition
    assert "mobile_topup" in definition
    assert "binance_service" in definition
