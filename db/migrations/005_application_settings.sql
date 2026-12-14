CREATE TABLE public.settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    pharmacy_name TEXT NOT NULL DEFAULT '',
    pharmacy_phone TEXT NOT NULL DEFAULT '',
    pharmacy_email TEXT NOT NULL DEFAULT '',
    critical_stock_limit INTEGER NOT NULL DEFAULT 3
        CHECK (critical_stock_limit >= 0),
    expiry_warning_days INTEGER NOT NULL DEFAULT 30
        CHECK (expiry_warning_days IN (7, 15, 30, 60)),
    weekly_report BOOLEAN NOT NULL DEFAULT FALSE,
    monthly_report BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO public.settings (id)
VALUES (1);
