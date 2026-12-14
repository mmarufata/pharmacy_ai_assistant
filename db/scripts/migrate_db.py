"""Controlled Product Soft Delete migration utilities."""

import re

from sqlalchemy import inspect, text
from sqlalchemy.dialects import postgresql


LEGACY = "LEGACY"
MIGRATED = "MIGRATED"
FRESH = "FRESH"
INCONSISTENT = "INCONSISTENT"


OLD_COLUMNS = (
    "product_id",
    "name",
    "barcode",
    "category",
    "stock_quantity",
    "min_stock_level",
    "price",
    "expiry_date",
    "supplier_id",
)

NEW_COLUMNS = OLD_COLUMNS + (
    "is_active",
    "deleted_at",
)

OLD_CONSTRAINTS = {
    "ck_products_stock_nonneg":
        "stock_quantity >= 0",
    "ck_products_price_nonneg":
        "price >= 0::numeric",
    "ck_products_min_stock_nonneg":
        "min_stock_level >= 0",
}

NEW_CONSTRAINTS = {
    **OLD_CONSTRAINTS,
    "ck_products_soft_delete_state":
        "is_active = true AND deleted_at IS NULL OR "
        "is_active = false AND deleted_at IS NOT NULL",
    "ck_products_inactive_stock_zero":
        "is_active = true OR stock_quantity = 0",
}

COLUMN_TYPES = {
    "product_id": "INTEGER",
    "name": "VARCHAR(200)",
    "barcode": "VARCHAR(32)",
    "category": "VARCHAR(80)",
    "stock_quantity": "INTEGER",
    "min_stock_level": "INTEGER",
    "price": "NUMERIC(12, 2)",
    "expiry_date": "DATE",
    "supplier_id": "INTEGER",
    "is_active": "BOOLEAN",
    "deleted_at": "TIMESTAMP WITH TIME ZONE",
}

NULLABLE_COLUMNS = {
    "expiry_date",
    "supplier_id",
    "deleted_at",
}


def normalize_sql(value):
    return re.sub(r"\s+", " ", value.strip().lower())


def detect_schema_state(conn):
    """Inspect schema without modifying database objects."""

    inspector = inspect(conn)

    has_products = (
        "products" in inspector.get_table_names(
            schema="public"
        )
    )

    has_ai_schema = inspector.has_schema("ai")

    has_view = (
        has_ai_schema
        and "products" in inspector.get_view_names(
            schema="ai"
        )
    )

    if not has_products:
        other_objects = conn.execute(text("""
            SELECT EXISTS (
                SELECT 1
                FROM pg_class c
                JOIN pg_namespace n
                    ON n.oid = c.relnamespace
                WHERE n.nspname IN ('public', 'ai')
                  AND c.relname = 'products'
            )
        """)).scalar_one()

        return (
            INCONSISTENT
            if other_objects
            else FRESH
        )

    if not has_view:
        return INCONSISTENT

    columns = inspector.get_columns(
        "products", schema="public"
    )

    names = tuple(c["name"] for c in columns)

    view_columns = tuple(
        c["name"]
        for c in inspector.get_columns(
            "products", schema="ai"
        )
    )

    if (
        names == OLD_COLUMNS
        and view_columns == OLD_COLUMNS
    ):
        state = LEGACY
        expected_constraints = OLD_CONSTRAINTS

    elif (
        names == NEW_COLUMNS
        and view_columns ==
            OLD_COLUMNS + ("is_active",)
    ):
        state = MIGRATED
        expected_constraints = NEW_CONSTRAINTS

    else:
        return INCONSISTENT

    for column in columns:
        name = column["name"]

        actual_type = column["type"].compile(
            dialect=postgresql.dialect()
        )

        if actual_type != COLUMN_TYPES[name]:
            return INCONSISTENT

        if column["nullable"] != (
            name in NULLABLE_COLUMNS
        ):
            return INCONSISTENT

        default = column["default"]

        if name == "product_id":
            if not default or not default.startswith(
                "nextval("
            ):
                return INCONSISTENT

        elif name == "is_active":
            if str(default).lower() != "true":
                return INCONSISTENT

        elif default is not None:
            return INCONSISTENT

    constraints = {
        c["name"]: normalize_sql(c["sqltext"])
        for c in inspector.get_check_constraints(
            "products", schema="public"
        )
    }

    expected = {
        name: normalize_sql(sql)
        for name, sql in expected_constraints.items()
    }

    if constraints != expected:
        return INCONSISTENT

    invalid_constraints = conn.execute(text("""
        SELECT COUNT(*)
        FROM pg_constraint
        WHERE conrelid = 'public.products'::regclass
          AND contype = 'c'
          AND NOT convalidated
    """)).scalar_one()

    if invalid_constraints:
        return INCONSISTENT

    pk = inspector.get_pk_constraint(
        "products", schema="public"
    )

    if pk["constrained_columns"] != ["product_id"]:
        return INCONSISTENT

    unique = inspector.get_unique_constraints(
        "products", schema="public"
    )

    if not any(
        c["column_names"] == ["barcode"]
        for c in unique
    ):
        return INCONSISTENT

    fks = inspector.get_foreign_keys(
        "products", schema="public"
    )

    if not any(
        fk["constrained_columns"] == ["supplier_id"]
        and fk["referred_table"] == "suppliers"
        and fk["referred_schema"] in (None, "public")
        and fk["referred_columns"] == ["supplier_id"]
        for fk in fks
    ):
        return INCONSISTENT

    definition = conn.execute(text("""
        SELECT pg_get_viewdef(
            'ai.products'::regclass, TRUE
        )
    """)).scalar_one()

    actual_view = normalize_sql(definition)

    selected = ", ".join(view_columns)

    allowed_views = {
        normalize_sql(
            f"SELECT {selected} FROM products;"
        ),
        normalize_sql(
            f"SELECT {selected} FROM public.products;"
        ),
    }

    if actual_view not in allowed_views:
        return INCONSISTENT

    dependencies = conn.execute(text("""
        SELECT DISTINCT n.nspname, c.relname
        FROM pg_rewrite r
        JOIN pg_depend d
          ON d.classid = 'pg_rewrite'::regclass
         AND d.objid = r.oid
         AND d.refclassid = 'pg_class'::regclass
        JOIN pg_class c
          ON c.oid = d.refobjid
        JOIN pg_namespace n
          ON n.oid = c.relnamespace
        WHERE r.ev_class = 'ai.products'::regclass
          AND c.oid <> r.ev_class
    """)).all()

    if set(map(tuple, dependencies)) != {
        ("public", "products")
    }:
        return INCONSISTENT

    return state


# Product Soft Delete migration configuration.

MIGRATION_SHA256 = (
    "377e1189d32ef9f2dbb3a61e683e6dd90"
    "debfac7cd6311c4b7c3456b7c455c78"
)

APPLIED = "APPLIED"
ALREADY_APPLIED = "ALREADY_APPLIED"

ALLOWED_MIGRATION_DATABASES = frozenset({
    "pharmacy_test"
})

MIGRATION_LOCK_ID = 74455967


def load_migration_statements():
    """Load and verify the approved migration SQL file."""

    from pathlib import Path
    import hashlib

    path = (
        Path(__file__).resolve().parent.parent
        / "migrations"
        / "001_product_soft_delete.sql"
    )

    raw = path.read_bytes()

    actual_hash = hashlib.sha256(raw).hexdigest()

    if actual_hash != MIGRATION_SHA256:
        raise RuntimeError(
            "Migration SQL checksum mismatch."
        )

    source = raw.decode("utf-8-sig")

    source = "\n".join(
        line
        for line in source.splitlines()
        if not line.strip().startswith("--")
    )

    statements = [
        statement.strip()
        for statement in source.split(";")
        if statement.strip()
    ]

    expected_prefixes = (
        "alter table public.products add column",
        "alter table public.products add constraint "
        "ck_products_soft_delete_state",
        "alter table public.products add constraint "
        "ck_products_inactive_stock_zero",
        "create or replace view ai.products as",
    )

    if len(statements) != len(expected_prefixes):
        raise RuntimeError(
            "Unexpected migration statement count."
        )

    for statement, prefix in zip(
        statements, expected_prefixes
    ):
        if not normalize_sql(statement).startswith(prefix):
            raise RuntimeError(
                "Unexpected migration statement."
            )

    return statements


def apply_product_migration(conn):
    """Apply migration inside a caller-owned transaction.

    The caller must roll back the transaction on any error.
    This function does not commit or change database roles.
    """

    if not conn.in_transaction():
        raise RuntimeError(
            "An explicit transaction is required."
        )

    database = conn.execute(text(
        "SELECT current_database()"
    )).scalar_one()

    if database not in ALLOWED_MIGRATION_DATABASES:
        raise RuntimeError(
            "Migration is not allowed on this database."
        )

    statements = load_migration_statements()

    conn.execute(text(
        "SET LOCAL lock_timeout = '5s'"
    ))

    conn.execute(
        text(
            "SELECT pg_advisory_xact_lock(:lock_id)"
        ),
        {"lock_id": MIGRATION_LOCK_ID}
    )

    state = detect_schema_state(conn)

    if state not in (LEGACY, MIGRATED):
        raise RuntimeError(
            f"Unsupported schema state: {state}"
        )

    conn.execute(text(
        "LOCK TABLE public.products "
        "IN ACCESS EXCLUSIVE MODE"
    ))

    state = detect_schema_state(conn)

    if state == MIGRATED:
        return ALREADY_APPLIED

    if state != LEGACY:
        raise RuntimeError(
            f"Unexpected locked schema state: {state}"
        )

    # A savepoint protects against partial migration
    # if post-migration validation raises an exception.
    with conn.begin_nested():

        for statement in statements:
            conn.exec_driver_sql(statement)

        final_state = detect_schema_state(conn)

        if final_state != MIGRATED:
            raise RuntimeError(
                "Post-migration schema validation failed."
            )

    return APPLIED


# Customer contact fields migration

CUSTOMER_MIGRATION_SHA256 = "df9e92531e141b67a3277d3144cee233d034d965932c763e1f71b246561cbfef"


def apply_customer_migration(conn):
    from pathlib import Path
    import hashlib
    from sqlalchemy import inspect, text

    if not conn.in_transaction():
        raise RuntimeError("Explicit transaction required.")

    database = conn.execute(text(
        "SELECT current_database()"
    )).scalar_one()

    if database not in ALLOWED_MIGRATION_DATABASES:
        raise RuntimeError("Migration database not allowed.")

    path = (
        Path(__file__).resolve().parent.parent
        / "migrations"
        / "002_customer_contact_fields.sql"
    )

    raw = path.read_bytes()

    if hashlib.sha256(raw).hexdigest() != CUSTOMER_MIGRATION_SHA256:
        raise RuntimeError("Customer migration checksum mismatch.")

    conn.execute(text("SET LOCAL lock_timeout = '5s'"))

    conn.execute(text(
        "SELECT pg_advisory_xact_lock(:id)"
    ), {"id": MIGRATION_LOCK_ID})

    conn.execute(text(
        "LOCK TABLE public.customers IN ACCESS EXCLUSIVE MODE"
    ))

    expected = {
        "phone": "VARCHAR(11)",
        "email": "VARCHAR(254)",
        "notes": "VARCHAR(500)",
        "created_at": "TIMESTAMP WITH TIME ZONE"
    }

    def columns():
        return {
            c["name"]: c
            for c in inspect(conn).get_columns(
                "customers", schema="public"
            )
        }

    def validate():
        current = columns()

        for name, expected_type in expected.items():
            column = current[name]

            actual_type = column["type"].compile(
                dialect=postgresql.dialect()
            )

            if actual_type != expected_type:
                raise RuntimeError("Invalid type: " + name)

            if not column["nullable"]:
                raise RuntimeError("Invalid nullability: " + name)

            default = column["default"]

            if name == "created_at":
                if str(default).lower() not in (
                    "current_timestamp", "now()"
                ):
                    raise RuntimeError("Invalid created_at default.")
            elif default is not None:
                raise RuntimeError("Unexpected default: " + name)

    current = columns()
    present = set(expected).intersection(current)

    if present == set(expected):
        validate()
        return ALREADY_APPLIED

    if present:
        raise RuntimeError("Partial customer migration detected.")

    with conn.begin_nested():
        for statement in raw.decode("utf-8").split(";"):
            if statement.strip():
                conn.exec_driver_sql(statement.strip())

        validate()

    return APPLIED

