CREATE TABLE public.user_permissions (

    user_id INTEGER NOT NULL
        REFERENCES public.users(user_id),

    permission_key VARCHAR(40) NOT NULL,

    allowed BOOLEAN NOT NULL,

    updated_by INTEGER NOT NULL
        REFERENCES public.users(user_id),

    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT user_permissions_pk
        PRIMARY KEY (user_id, permission_key),

    CONSTRAINT user_permissions_key_check
        CHECK (permission_key IN (
            'sales_financials',
            'create_sales',
            'refund_sales',
            'edit_products',
            'manage_customers',
            'manage_prescriptions',
            'use_ai'
        ))
);
