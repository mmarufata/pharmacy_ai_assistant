CREATE TABLE IF NOT EXISTS public.ai_report_history (
    report_id BIGSERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES public.users(user_id),
    title TEXT NOT NULL,
    report_status TEXT NOT NULL
        CHECK (report_status IN ('ok', 'partial')),
    report_data JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
