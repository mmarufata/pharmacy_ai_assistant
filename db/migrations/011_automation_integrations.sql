CREATE TABLE public.integration_runs (

    run_id BIGSERIAL PRIMARY KEY,

    source_name VARCHAR(80) NOT NULL,
    file_name VARCHAR(255) NOT NULL,
    file_hash VARCHAR(64) NOT NULL,

    status VARCHAR(20) NOT NULL,

    rows_total INTEGER NOT NULL,
    rows_valid INTEGER NOT NULL,
    rows_invalid INTEGER NOT NULL,

    changed_count INTEGER NOT NULL DEFAULT 0,

    created_by INTEGER NOT NULL
        REFERENCES public.users(user_id),

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    applied_by INTEGER
        REFERENCES public.users(user_id),

    applied_at TIMESTAMPTZ,

    CONSTRAINT integration_runs_status_check
        CHECK (status IN ('previewed', 'invalid', 'applied')),

    CONSTRAINT integration_runs_counts_check
        CHECK (
            rows_total > 0
            AND rows_valid >= 0
            AND rows_invalid >= 0
            AND rows_valid + rows_invalid = rows_total
            AND changed_count >= 0
            AND changed_count <= rows_valid
        ),

    CONSTRAINT integration_runs_applied_check
        CHECK (
            (status = 'applied'
                AND applied_by IS NOT NULL
                AND applied_at IS NOT NULL)
            OR
            (status <> 'applied'
                AND applied_by IS NULL
                AND applied_at IS NULL)
        )
);


CREATE TABLE public.integration_run_items (

    item_id BIGSERIAL PRIMARY KEY,

    run_id BIGINT NOT NULL
        REFERENCES public.integration_runs(run_id),

    row_number INTEGER NOT NULL,

    input_barcode VARCHAR(64) NOT NULL,

    product_id INTEGER
        REFERENCES public.products(product_id)
        ON DELETE SET NULL,

    matched_barcode VARCHAR(32),

    previous_stock INTEGER,
    target_stock INTEGER,

    error_message VARCHAR(255),

    CONSTRAINT integration_items_row_unique
        UNIQUE (run_id, row_number),

    CONSTRAINT integration_items_stock_check
        CHECK (
            (previous_stock IS NULL OR previous_stock >= 0)
            AND
            (target_stock IS NULL OR target_stock >= 0)
        )
);
