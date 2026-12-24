"""Дані бізнес-логіки та адміністрування"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

AUDIT_ACTIONS = (
    "login_succeeded",
    "login_failed",
    "password_changed",
    "account_deleted",
    "user_changed",
    "device_revoked",
    "setting_changed",
    "tariff_changed",
    "catalog_changed",
    "backup_created",
    "backup_restored",
    "certificate_replaced",
)

NEW_SETTINGS = {
    "metering_uncertainty": 0.02,
    "low_runtime_minutes": 30,
    "device_offline_minutes": 10,
    "test_degradation_threshold": 0.20,
}

# Планові умови з таблиці 2 документа Vision & Scope.
TARIFFS = (
    ("basic", "Базовий", "Basic", 0, 1),
    ("premium", "Преміум", "Premium", 99, 5),
    ("business", "Бізнес", "Business", 299, 20),
)

APPLIANCE_TYPES = (
    ("router", "Маршрутизатор Wi-Fi", "Wi-Fi router", 9, 0.15),
    ("led_lamp", "Світлодіодна лампа USB", "USB LED lamp", 5, 0.05),
    ("phone", "Заряджання смартфона", "Smartphone charging", 10, 0.25),
    ("fan", "Вентилятор USB", "USB fan", 4, 0.10),
)

# Таблиця forecasts до цієї версії не заповнювалася, тому типові значення не потрібні.
FORECAST_COLUMNS = (
    sa.Column("reference_test_count", sa.Integer(), nullable=False),
    sa.Column("completeness", sa.Double(), nullable=True),
    sa.Column("average_power_w", sa.Double(), nullable=False),
    sa.Column("lower_minutes", sa.Double(), nullable=False),
    sa.Column("upper_minutes", sa.Double(), nullable=False),
    sa.Column("warnings", postgresql.JSONB(), nullable=False),
    sa.Column(
        "explanation_source",
        sa.Enum(
            "llm",
            "template",
            name="explanation_source",
            native_enum=False,
            create_constraint=True,
            length=32,
        ),
        nullable=True,
    ),
    sa.Column("actual_minutes", sa.Double(), nullable=True),
    sa.Column("relative_error", sa.Double(), nullable=True),
)


def _create_audit_log() -> None:
    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("actor_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "action",
            sa.Enum(
                *AUDIT_ACTIONS,
                name="action",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("target", sa.String(length=120), nullable=True),
        sa.Column("details", postgresql.JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_log")),
    )
    op.create_index("ix_audit_log_occurred", "audit_log", ["occurred_at"])


def _create_tariffs() -> None:
    tariffs = op.create_table(
        "tariffs",
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name_uk", sa.String(length=120), nullable=False),
        sa.Column("name_en", sa.String(length=120), nullable=False),
        sa.Column("monthly_price_uah", sa.Numeric(10, 2), nullable=False),
        sa.Column("max_sources", sa.Integer(), nullable=False),
        sa.CheckConstraint("monthly_price_uah >= 0", name=op.f("ck_tariffs_price_not_negative")),
        sa.CheckConstraint("max_sources > 0", name=op.f("ck_tariffs_max_sources_positive")),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_tariffs")),
    )
    columns = ("code", "name_uk", "name_en", "monthly_price_uah", "max_sources")
    op.bulk_insert(tariffs, [dict(zip(columns, row, strict=True)) for row in TARIFFS])
    op.add_column(
        "users",
        sa.Column("tariff_code", sa.String(length=32), server_default="basic", nullable=False),
    )
    op.alter_column("users", "tariff_code", server_default=None)
    op.create_foreign_key(
        op.f("fk_users_tariff_code"), "users", "tariffs", ["tariff_code"], ["code"]
    )


def _create_appliance_types() -> None:
    appliance_types = op.create_table(
        "appliance_types",
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name_uk", sa.String(length=120), nullable=False),
        sa.Column("name_en", sa.String(length=120), nullable=False),
        sa.Column("power_w", sa.Double(), nullable=False),
        sa.Column("power_uncertainty", sa.Double(), nullable=False),
        sa.CheckConstraint("power_w > 0", name=op.f("ck_appliance_types_power_positive")),
        sa.CheckConstraint(
            "power_uncertainty >= 0 AND power_uncertainty < 1",
            name=op.f("ck_appliance_types_uncertainty_range"),
        ),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_appliance_types")),
    )
    columns = ("code", "name_uk", "name_en", "power_w", "power_uncertainty")
    op.bulk_insert(
        appliance_types, [dict(zip(columns, row, strict=True)) for row in APPLIANCE_TYPES]
    )


def upgrade() -> None:
    _create_audit_log()
    _create_tariffs()
    _create_appliance_types()
    for column in FORECAST_COLUMNS:
        op.add_column("forecasts", column)
    settings = sa.table("calculation_settings", sa.column("key"), sa.column("value"))
    op.bulk_insert(settings, [{"key": key, "value": value} for key, value in NEW_SETTINGS.items()])


def downgrade() -> None:
    settings = sa.table("calculation_settings", sa.column("key"))
    op.execute(settings.delete().where(settings.c.key.in_(NEW_SETTINGS)))
    for column in reversed(FORECAST_COLUMNS):
        op.drop_column("forecasts", column.name)
    op.drop_constraint(op.f("fk_users_tariff_code"), "users", type_="foreignkey")
    op.drop_column("users", "tariff_code")
    for table in ("appliance_types", "tariffs", "audit_log"):
        op.drop_table(table)
