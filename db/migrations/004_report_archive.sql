ALTER TABLE public.report_history
    ADD COLUMN IF NOT EXISTS period_start DATE,
    ADD COLUMN IF NOT EXISTS period_end DATE,
    ADD COLUMN IF NOT EXISTS generation_source VARCHAR(20),
    ADD COLUMN IF NOT EXISTS report_data JSONB,
    ADD COLUMN IF NOT EXISTS schedule_key VARCHAR(150);

ALTER TABLE public.report_history
    ADD CONSTRAINT report_archive_period_check
    CHECK (
        (period_start IS NULL AND period_end IS NULL)
        OR (
            period_start IS NOT NULL
            AND period_end IS NOT NULL
            AND period_start <= period_end
        )
    );

ALTER TABLE public.report_history
    ADD CONSTRAINT report_archive_source_check
    CHECK (
        generation_source IS NULL
        OR generation_source IN ('manual', 'scheduled')
    );

ALTER TABLE public.report_history
    ADD CONSTRAINT report_archive_data_check
    CHECK (
        report_data IS NULL
        OR jsonb_typeof(report_data) = 'object'
    );

ALTER TABLE public.report_history
    ADD CONSTRAINT report_archive_complete_check
    CHECK (
        (
            generation_source IS NULL
            AND period_start IS NULL
            AND period_end IS NULL
            AND report_data IS NULL
            AND schedule_key IS NULL
        )
        OR (
            generation_source IS NOT NULL
            AND period_start IS NOT NULL
            AND period_end IS NOT NULL
            AND report_data IS NOT NULL
            AND (
                (
                    generation_source = 'manual'
                    AND schedule_key IS NULL
                )
                OR (
                    generation_source = 'scheduled'
                    AND schedule_key IS NOT NULL
                )
            )
        )
    );

CREATE UNIQUE INDEX report_archive_schedule_unique
ON public.report_history (schedule_key)
WHERE schedule_key IS NOT NULL;
