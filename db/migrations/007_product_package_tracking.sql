CREATE TABLE public.product_packages (

    package_id BIGSERIAL PRIMARY KEY,

    product_id INTEGER NOT NULL
        REFERENCES public.products(product_id),

    gtin VARCHAR(14) NOT NULL,

    serial_number VARCHAR(20) NOT NULL,

    lot_number VARCHAR(20) NOT NULL,

    expiry_date DATE NOT NULL,

    status VARCHAR(24) NOT NULL DEFAULT 'in_stock',

    supplier_id INTEGER
        REFERENCES public.suppliers(supplier_id),

    registered_by INTEGER NOT NULL
        REFERENCES public.users(user_id),

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT product_packages_gtin_serial_unique
        UNIQUE (gtin, serial_number),

    CONSTRAINT product_packages_gtin_check
        CHECK (gtin ~ '^[0-9]{14}$'),

    CONSTRAINT product_packages_serial_check
        CHECK (length(trim(serial_number)) > 0),

    CONSTRAINT product_packages_lot_check
        CHECK (length(trim(lot_number)) > 0),

    CONSTRAINT product_packages_status_check
        CHECK (status IN (
            'in_stock',
            'reserved',
            'sold',
            'returned_to_supplier',
            'quarantined'
        ))
);


CREATE TABLE public.product_package_events (

    event_id BIGSERIAL PRIMARY KEY,

    package_id BIGINT NOT NULL
        REFERENCES public.product_packages(package_id),

    event_type VARCHAR(30) NOT NULL,

    from_status VARCHAR(24),

    to_status VARCHAR(24) NOT NULL,

    user_id INTEGER NOT NULL
        REFERENCES public.users(user_id),

    stock_movement_id INTEGER
        REFERENCES public.stock_movements(movement_id),

    sale_item_id INTEGER
        REFERENCES public.sale_items(sale_item_id),

    note VARCHAR(255),

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT package_events_type_check
        CHECK (event_type IN (
            'register_existing',
            'receive',
            'reserve',
            'release',
            'sell',
            'sale_refund',
            'return_to_supplier',
            'quarantine',
            'restore'
        )),

    CONSTRAINT package_events_from_status_check
        CHECK (from_status IS NULL OR from_status IN (
            'in_stock',
            'reserved',
            'sold',
            'returned_to_supplier',
            'quarantined'
        )),

    CONSTRAINT package_events_to_status_check
        CHECK (to_status IN (
            'in_stock',
            'reserved',
            'sold',
            'returned_to_supplier',
            'quarantined'
        )),

    CONSTRAINT package_events_transition_check
        CHECK (from_status IS DISTINCT FROM to_status)
);


CREATE INDEX idx_product_packages_product_status
    ON public.product_packages(product_id, status);

CREATE INDEX idx_product_packages_expiry
    ON public.product_packages(expiry_date)
    WHERE status IN ('in_stock', 'reserved');

CREATE INDEX idx_package_events_package_time
    ON public.product_package_events(package_id, created_at);
