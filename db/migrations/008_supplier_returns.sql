ALTER TABLE public.stock_movements
    DROP CONSTRAINT ck_stock_movement_type,
    DROP CONSTRAINT ck_stock_movement_sign,

    ADD CONSTRAINT ck_stock_movement_type
        CHECK (
            movement_type IN (
                'stock_in', 'sale', 'return', 'waste',
                'count_adjustment', 'supplier_return'
            )
        ),

    ADD CONSTRAINT ck_stock_movement_sign
        CHECK (
            (
                movement_type IN ('stock_in', 'return')
                AND quantity > 0
            )
            OR (
                movement_type IN (
                    'sale', 'waste', 'supplier_return'
                )
                AND quantity < 0
            )
            OR movement_type = 'count_adjustment'
        );


CREATE TABLE public.supplier_returns (

    return_id BIGSERIAL PRIMARY KEY,

    package_id BIGINT NOT NULL
        REFERENCES public.product_packages(package_id),

    supplier_id INTEGER NOT NULL
        REFERENCES public.suppliers(supplier_id),

    stock_movement_id INTEGER NOT NULL
        REFERENCES public.stock_movements(movement_id),

    reason VARCHAR(255) NOT NULL,

    returned_by INTEGER NOT NULL
        REFERENCES public.users(user_id),

    returned_at TIMESTAMPTZ NOT NULL
        DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT supplier_returns_package_unique
        UNIQUE (package_id),

    CONSTRAINT supplier_returns_movement_unique
        UNIQUE (stock_movement_id),

    CONSTRAINT supplier_returns_reason_check
        CHECK (length(trim(reason)) > 0)
);

CREATE INDEX idx_supplier_returns_supplier_date
    ON public.supplier_returns(supplier_id, returned_at);
