"""Початкова структура бази даних"""

from datetime import date

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# Місяці, для яких одразу створюються секції таблиці вимірювань.
FIRST_PARTITION = date(2026, 12, 1)
PARTITION_COUNT = 13

# Початкові порогові значення з розділу 3.1.1 документа Vision & Scope.
CALCULATION_SETTINGS = {
    "min_session_completeness": 0.90,
    "min_test_completeness": 0.95,
    "max_test_power_deviation": 0.15,
    "max_test_temperature_deviation_c": 5,
    "min_comparable_tests": 3,
    "default_energy_uncertainty": 0.20,
}

# Порядок ураховує зовнішні ключі: спершу вилучаються залежні таблиці.
TABLES_TO_DROP = (
    "measurements",
    "measurement_aggregates",
    "forecasts",
    "calibrations",
    "load_profile_items",
    "events",
    "discharge_sessions",
    "devices",
    "user_sessions",
    "site_members",
    "power_sources",
    "outages",
    "load_profiles",
    "appliances",
    "users",
    "sites",
    "calculation_settings",
)


def _add_months(start: date, months: int) -> date:
    """Повертає перший день місяця, що настає через задану кількість місяців."""
    years, month_index = divmod(start.month - 1 + months, 12)
    return date(start.year + years, month_index + 1, 1)


def _create_measurement_partitions() -> None:
    """Створює місячні секції та секцію для записів поза їхніми межами."""
    for index in range(PARTITION_COUNT):
        start = _add_months(FIRST_PARTITION, index)
        end = _add_months(FIRST_PARTITION, index + 1)
        op.execute(
            f"CREATE TABLE measurements_{start:%Y_%m} PARTITION OF measurements "
            f"FOR VALUES FROM ('{start} 00:00+00') TO ('{end} 00:00+00')"
        )
    op.execute("CREATE TABLE measurements_default PARTITION OF measurements DEFAULT")


def upgrade() -> None:
    op.create_table(
        "calculation_settings",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("value", sa.Double(), nullable=False),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_calculation_settings")),
    )
    op.create_table(
        "sites",
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("address", sa.String(length=255), nullable=True),
        sa.Column("time_zone", sa.String(length=64), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sites")),
    )
    op.create_table(
        "users",
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column(
            "system_role",
            sa.Enum(
                "user",
                "data_admin",
                "system_admin",
                name="system_role",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column(
            "locale",
            sa.Enum(
                "uk", "en", name="locale", native_enum=False, create_constraint=True, length=32
            ),
            nullable=False,
        ),
        sa.Column("time_zone", sa.String(length=64), nullable=False),
        sa.Column(
            "temperature_unit",
            sa.Enum(
                "celsius",
                "fahrenheit",
                name="temperature_unit",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("email", name=op.f("uq_users_email")),
    )
    op.create_table(
        "appliances",
        sa.Column("site_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("power_w", sa.Double(), nullable=False),
        sa.Column("power_uncertainty", sa.Double(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "power_uncertainty >= 0 AND power_uncertainty < 1",
            name=op.f("ck_appliances_uncertainty_range"),
        ),
        sa.CheckConstraint("power_w > 0", name=op.f("ck_appliances_power_positive")),
        sa.ForeignKeyConstraint(
            ["site_id"], ["sites.id"], name=op.f("fk_appliances_site_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_appliances")),
    )
    op.create_index(op.f("ix_appliances_site_id"), "appliances", ["site_id"], unique=False)
    op.create_table(
        "load_profiles",
        sa.Column("site_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["site_id"], ["sites.id"], name=op.f("fk_load_profiles_site_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_load_profiles")),
    )
    op.create_index(op.f("ix_load_profiles_site_id"), "load_profiles", ["site_id"], unique=False)
    op.create_table(
        "outages",
        sa.Column("site_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "origin",
            sa.Enum(
                "manual",
                "device",
                name="origin",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("ended_at > started_at", name=op.f("ck_outages_period")),
        sa.ForeignKeyConstraint(
            ["site_id"], ["sites.id"], name=op.f("fk_outages_site_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_outages")),
    )
    op.create_index("ix_outages_site_started", "outages", ["site_id", "started_at"], unique=False)
    op.create_index(
        "uq_outages_active_site",
        "outages",
        ["site_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.create_table(
        "power_sources",
        sa.Column("site_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("manufacturer", sa.String(length=120), nullable=True),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column("nominal_energy_wh", sa.Double(), nullable=False),
        sa.Column("usable_energy_wh", sa.Double(), nullable=False),
        sa.Column("output_voltage_v", sa.Double(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "nominal_energy_wh > 0", name=op.f("ck_power_sources_nominal_energy_positive")
        ),
        sa.CheckConstraint(
            "output_voltage_v > 0", name=op.f("ck_power_sources_output_voltage_positive")
        ),
        sa.CheckConstraint(
            "usable_energy_wh > 0", name=op.f("ck_power_sources_usable_energy_positive")
        ),
        sa.ForeignKeyConstraint(
            ["site_id"], ["sites.id"], name=op.f("fk_power_sources_site_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_power_sources")),
    )
    op.create_index(op.f("ix_power_sources_site_id"), "power_sources", ["site_id"], unique=False)
    op.create_table(
        "site_members",
        sa.Column("site_id", sa.BigInteger(), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "role",
            sa.Enum(
                "viewer", "owner", name="role", native_enum=False, create_constraint=True, length=32
            ),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["site_id"], ["sites.id"], name=op.f("fk_site_members_site_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_site_members_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("site_id", "user_id", name=op.f("pk_site_members")),
    )
    op.create_index(op.f("ix_site_members_user_id"), "site_members", ["user_id"], unique=False)
    op.create_table(
        "user_sessions",
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_user_sessions_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_user_sessions_token_hash")),
    )
    op.create_index(op.f("ix_user_sessions_user_id"), "user_sessions", ["user_id"], unique=False)
    op.create_table(
        "devices",
        sa.Column("source_id", sa.BigInteger(), nullable=False),
        sa.Column("serial_number", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("firmware_version", sa.String(length=32), nullable=True),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["power_sources.id"],
            name=op.f("fk_devices_source_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_devices")),
        sa.UniqueConstraint("serial_number", name=op.f("uq_devices_serial_number")),
    )
    op.create_index(op.f("ix_devices_source_id"), "devices", ["source_id"], unique=False)
    op.create_index(
        "uq_devices_active_source",
        "devices",
        ["source_id"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_table(
        "discharge_sessions",
        sa.Column("source_id", sa.BigInteger(), nullable=False),
        sa.Column("outage_id", sa.BigInteger(), nullable=True),
        sa.Column("load_profile_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "kind",
            sa.Enum(
                "outage",
                "control_test",
                "other",
                name="kind",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_fully_charged", sa.Boolean(), nullable=False),
        sa.Column("is_full_discharge", sa.Boolean(), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "outage_id IS NULL OR kind = 'outage'", name=op.f("ck_discharge_sessions_outage_kind")
        ),
        sa.CheckConstraint("ended_at > started_at", name=op.f("ck_discharge_sessions_period")),
        sa.ForeignKeyConstraint(
            ["load_profile_id"],
            ["load_profiles.id"],
            name=op.f("fk_discharge_sessions_load_profile_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["outage_id"],
            ["outages.id"],
            name=op.f("fk_discharge_sessions_outage_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["power_sources.id"],
            name=op.f("fk_discharge_sessions_source_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discharge_sessions")),
    )
    op.create_index(
        op.f("ix_discharge_sessions_load_profile_id"),
        "discharge_sessions",
        ["load_profile_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_discharge_sessions_outage_id"), "discharge_sessions", ["outage_id"], unique=False
    )
    op.create_index(
        "ix_discharge_sessions_source_started",
        "discharge_sessions",
        ["source_id", "started_at"],
        unique=False,
    )
    op.create_index(
        "uq_discharge_sessions_active_source",
        "discharge_sessions",
        ["source_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.create_table(
        "events",
        sa.Column("site_id", sa.BigInteger(), nullable=False),
        sa.Column("source_id", sa.BigInteger(), nullable=True),
        sa.Column("outage_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "type",
            sa.Enum(
                "outage_started",
                "outage_ended",
                "low_runtime",
                "device_offline",
                "test_degradation",
                name="type",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.ForeignKeyConstraint(
            ["outage_id"], ["outages.id"], name=op.f("fk_events_outage_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["site_id"], ["sites.id"], name=op.f("fk_events_site_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["power_sources.id"],
            name=op.f("fk_events_source_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_events")),
    )
    op.create_index(op.f("ix_events_outage_id"), "events", ["outage_id"], unique=False)
    op.create_index("ix_events_site_occurred", "events", ["site_id", "occurred_at"], unique=False)
    op.create_index(op.f("ix_events_source_id"), "events", ["source_id"], unique=False)
    op.create_table(
        "load_profile_items",
        sa.Column("profile_id", sa.BigInteger(), nullable=False),
        sa.Column("appliance_id", sa.BigInteger(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("start_minute", sa.Integer(), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=False),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.CheckConstraint(
            "duration_minutes > 0", name=op.f("ck_load_profile_items_duration_positive")
        ),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_load_profile_items_quantity_positive")),
        sa.CheckConstraint(
            "start_minute >= 0", name=op.f("ck_load_profile_items_start_not_negative")
        ),
        sa.ForeignKeyConstraint(
            ["appliance_id"],
            ["appliances.id"],
            name=op.f("fk_load_profile_items_appliance_id"),
            deferrable=True,
            initially="DEFERRED",
        ),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["load_profiles.id"],
            name=op.f("fk_load_profile_items_profile_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_load_profile_items")),
    )
    op.create_index(
        op.f("ix_load_profile_items_appliance_id"),
        "load_profile_items",
        ["appliance_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_load_profile_items_profile_id"), "load_profile_items", ["profile_id"], unique=False
    )
    op.create_table(
        "calibrations",
        sa.Column("device_id", sa.BigInteger(), nullable=False),
        sa.Column("performed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("voltage_gain", sa.Double(), nullable=False),
        sa.Column("voltage_offset_v", sa.Double(), nullable=False),
        sa.Column("current_gain", sa.Double(), nullable=False),
        sa.Column("current_offset_a", sa.Double(), nullable=False),
        sa.Column("note", sa.String(length=500), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.CheckConstraint(
            "voltage_gain > 0 AND current_gain > 0", name=op.f("ck_calibrations_gains_positive")
        ),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["devices.id"],
            name=op.f("fk_calibrations_device_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_calibrations")),
    )
    op.create_index(op.f("ix_calibrations_device_id"), "calibrations", ["device_id"], unique=False)
    op.create_table(
        "forecasts",
        sa.Column("source_id", sa.BigInteger(), nullable=False),
        sa.Column("session_id", sa.BigInteger(), nullable=True),
        sa.Column("load_profile_id", sa.BigInteger(), nullable=True),
        sa.Column("reference_energy_wh", sa.Double(), nullable=False),
        sa.Column("delivered_energy_wh", sa.Double(), nullable=False),
        sa.Column("predicted_minutes", sa.Double(), nullable=False),
        sa.Column("relative_uncertainty", sa.Double(), nullable=False),
        sa.Column("is_preliminary", sa.Boolean(), nullable=False),
        sa.Column("is_reliable", sa.Boolean(), nullable=False),
        sa.Column("explanation", sa.String(), nullable=True),
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "predicted_minutes >= 0", name=op.f("ck_forecasts_predicted_not_negative")
        ),
        sa.CheckConstraint(
            "relative_uncertainty >= 0", name=op.f("ck_forecasts_uncertainty_not_negative")
        ),
        sa.ForeignKeyConstraint(
            ["load_profile_id"],
            ["load_profiles.id"],
            name=op.f("fk_forecasts_load_profile_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["session_id"],
            ["discharge_sessions.id"],
            name=op.f("fk_forecasts_session_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_id"],
            ["power_sources.id"],
            name=op.f("fk_forecasts_source_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_forecasts")),
    )
    op.create_index(
        op.f("ix_forecasts_load_profile_id"), "forecasts", ["load_profile_id"], unique=False
    )
    op.create_index(op.f("ix_forecasts_session_id"), "forecasts", ["session_id"], unique=False)
    op.create_index(op.f("ix_forecasts_source_id"), "forecasts", ["source_id"], unique=False)
    op.create_table(
        "measurement_aggregates",
        sa.Column("device_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "period",
            sa.Enum(
                "hour", "day", name="period", native_enum=False, create_constraint=True, length=32
            ),
            nullable=False,
        ),
        sa.Column("bucket_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("record_count", sa.Integer(), nullable=False),
        sa.Column("covered_s", sa.Double(), nullable=False),
        sa.Column("energy_wh", sa.Double(), nullable=False),
        sa.Column("avg_power_w", sa.Double(), nullable=False),
        sa.Column("min_voltage_v", sa.Double(), nullable=False),
        sa.Column("max_temperature_c", sa.Double(), nullable=True),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["devices.id"],
            name=op.f("fk_measurement_aggregates_device_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "device_id", "period", "bucket_start", name=op.f("pk_measurement_aggregates")
        ),
    )
    op.create_table(
        "measurements",
        sa.Column("device_id", sa.BigInteger(), nullable=False),
        sa.Column("measured_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("boot_id", sa.Uuid(), nullable=False),
        sa.Column("sequence_no", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("duration_s", sa.Double(), nullable=False),
        sa.Column("avg_voltage_v", sa.Double(), nullable=False),
        sa.Column("avg_current_a", sa.Double(), nullable=False),
        sa.Column("avg_power_w", sa.Double(), nullable=False),
        sa.Column("temperature_c", sa.Double(), nullable=True),
        sa.Column("is_mains_present", sa.Boolean(), nullable=True),
        sa.Column("is_time_approximate", sa.Boolean(), nullable=False),
        sa.Column("is_valid", sa.Boolean(), nullable=False),
        sa.CheckConstraint("duration_s > 0", name=op.f("ck_measurements_duration_positive")),
        sa.ForeignKeyConstraint(
            ["device_id"],
            ["devices.id"],
            name=op.f("fk_measurements_device_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "device_id", "measured_at", "boot_id", "sequence_no", name=op.f("pk_measurements")
        ),
        postgresql_partition_by="RANGE (measured_at)",
    )
    _create_measurement_partitions()
    settings = sa.table("calculation_settings", sa.column("key"), sa.column("value"))
    op.bulk_insert(
        settings, [{"key": key, "value": value} for key, value in CALCULATION_SETTINGS.items()]
    )


def downgrade() -> None:
    for table in TABLES_TO_DROP:
        op.drop_table(table)
