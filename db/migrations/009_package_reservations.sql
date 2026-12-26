CREATE TABLE public.package_reservations (

    reservation_id BIGSERIAL PRIMARY KEY,

    package_id BIGINT NOT NULL
        REFERENCES public.product_packages(package_id),

    customer_id INTEGER NOT NULL
        REFERENCES public.customers(customer_id),

    status VARCHAR(16) NOT NULL DEFAULT 'active',

    due_date DATE,

    note VARCHAR(255),

    reserved_by INTEGER NOT NULL
        REFERENCES public.users(user_id),

    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    closed_by INTEGER
        REFERENCES public.users(user_id),

    closed_at TIMESTAMPTZ,

    CONSTRAINT package_reservations_status_check
        CHECK (status IN ('active', 'cancelled', 'delivered')),

    CONSTRAINT package_reservations_closed_check
        CHECK (
            (status = 'active'
                AND closed_at IS NULL
                AND closed_by IS NULL)
            OR
            (status IN ('cancelled', 'delivered')
                AND closed_at IS NOT NULL
                AND closed_by IS NOT NULL)
        )
);

CREATE UNIQUE INDEX idx_package_reservations_active
    ON public.package_reservations(package_id)
    WHERE status = 'active';

CREATE INDEX idx_package_reservations_customer_status
    ON public.package_reservations(customer_id, status);
