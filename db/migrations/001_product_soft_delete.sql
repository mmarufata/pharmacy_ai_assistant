-- Migration 001: Product Soft Delete
-- Existing product records must be preserved.
-- Execute inside a controlled transaction.

ALTER TABLE public.products
    ADD COLUMN is_active BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN deleted_at TIMESTAMPTZ NULL;

ALTER TABLE public.products
    ADD CONSTRAINT ck_products_soft_delete_state
    CHECK (
        (is_active = TRUE AND deleted_at IS NULL)
        OR
        (is_active = FALSE AND deleted_at IS NOT NULL)
    );

ALTER TABLE public.products
    ADD CONSTRAINT ck_products_inactive_stock_zero
    CHECK (
        is_active = TRUE OR stock_quantity = 0
    );

CREATE OR REPLACE VIEW ai.products AS
SELECT
    product_id,
    name,
    barcode,
    category,
    stock_quantity,
    min_stock_level,
    price,
    expiry_date,
    supplier_id,
    is_active
FROM public.products;
