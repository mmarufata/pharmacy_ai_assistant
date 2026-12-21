
import json
from datetime import date
from sqlalchemy import text

from web.postgres_db import get_engine
from web.report_service import build_report, ReportError
from web.audit_service import record_action


REPORT_NAMES = {
    "daily": "G\u00fcnl\u00fck Y\u00f6netim Raporu",
    "weekly": "Haftal\u0131k Y\u00f6netim Raporu",
    "monthly": "Ayl\u0131k Y\u00f6netim Raporu",
    "custom": "\u00d6zel D\u00f6nem Raporu"
}


def require_admin(conn, user_id):

    if type(user_id) is not int or user_id <= 0:
        raise PermissionError("Invalid user.")

    user = conn.execute(text("""
        SELECT role, is_active
        FROM public.users
        WHERE user_id = :user_id
    """), {"user_id": user_id}).mappings().one_or_none()

    if not user or not user["is_active"]:
        raise PermissionError("Inactive or missing user.")

    if user["role"] != "admin":
        raise PermissionError("Administrator required.")


def protect_database(conn):

    database = conn.execute(text(
        "SELECT current_database()"
    )).scalar_one()

    if database not in {"pharmacy_test", "pharmacy_db"}:
        raise ReportError("Report write protection enabled.")


def archive_report(
    user_id,
    report_type,
    start,
    end,
    source="manual",
    expiry_days=30
):

    if report_type not in REPORT_NAMES:
        raise ReportError("Invalid report type.")

    if source not in {"manual", "scheduled"}:
        raise ReportError("Invalid generation source.")

    if type(start) is not date or type(end) is not date:
        raise ReportError("Invalid report dates.")

    if start > end or (end - start).days > 366:
        raise ReportError("Invalid report period.")

    if source == "scheduled" and report_type not in {
        "weekly", "monthly"
    }:
        raise ReportError("Invalid scheduled report type.")

    schedule_key = None

    if source == "scheduled":

        schedule_key = (
            report_type + ":"
            + start.isoformat() + ":"
            + end.isoformat()
        )

    engine = get_engine()

    with engine.connect() as conn:

        protect_database(conn)
        require_admin(conn, user_id)

        if schedule_key:

            existing = conn.execute(text("""
                SELECT report_id
                FROM public.report_history
                WHERE schedule_key = :schedule_key
            """), {
                "schedule_key": schedule_key
            }).scalar_one_or_none()

            if existing is not None:

                return {
                    "success": True,
                    "report_id": existing,
                    "created": False
                }

    report = build_report(start, end, expiry_days)

    name = (
        REPORT_NAMES[report_type]
        + " | " + start.isoformat()
        + " - " + end.isoformat()
    )

    params = {
        "user_id": user_id,
        "name": name,
        "report_type": report_type,
        "start": start,
        "end": end,
        "source": source,
        "schedule_key": schedule_key,
        "report_data": json.dumps(
            report,
            ensure_ascii=False
        )
    }

    with engine.begin() as conn:

        protect_database(conn)

        conn.execute(text(
            "SET LOCAL lock_timeout = '5s'"
        ))

        require_admin(conn, user_id)

        report_id = conn.execute(text("""
            INSERT INTO public.report_history (
                user_id,
                name,
                report_type,
                report_status,
                description,
                period_start,
                period_end,
                generation_source,
                report_data,
                schedule_key
            )
            VALUES (
                :user_id,
                :name,
                :report_type,
                'completed',
                'EczaneAI management report',
                :start,
                :end,
                :source,
                CAST(:report_data AS jsonb),
                :schedule_key
            )
            ON CONFLICT (schedule_key)
                WHERE schedule_key IS NOT NULL
            DO NOTHING
            RETURNING report_id
        """), params).scalar_one_or_none()

        created = report_id is not None

        if not created:

            report_id = conn.execute(text("""
                SELECT report_id
                FROM public.report_history
                WHERE schedule_key = :schedule_key
            """), params).scalar_one()

        else:

            record_action(
                conn,
                user_id,
                "report_created",
                "Report #" + str(report_id)
                + " (" + source + ")"
            )

    return {
        "success": True,
        "report_id": report_id,
        "created": created
    }


def list_reports(user_id, limit=100):

    if type(limit) is not int or not 1 <= limit <= 200:
        raise ReportError("Invalid report limit.")

    with get_engine().connect() as conn:

        require_admin(conn, user_id)

        rows = conn.execute(text("""
            SELECT
                r.report_id,
                r.name,
                r.report_type,
                r.report_status,
                r.created_at,
                r.period_start,
                r.period_end,
                r.generation_source,
                r.report_data IS NOT NULL AS downloadable,
                CONCAT_WS(
                    ' ', u.first_name, u.last_name
                ) AS user_name

            FROM public.report_history r

            JOIN public.users u
                ON u.user_id = r.user_id

            ORDER BY r.created_at DESC, r.report_id DESC

            LIMIT :limit
        """), {"limit": limit}).mappings().all()

    return [
        {
            key: value.isoformat()
            if isinstance(value, date)
            else value
            for key, value in row.items()
        }
        for row in rows
    ]


def get_archived_report(user_id, report_id):

    with get_engine().connect() as conn:

        require_admin(conn, user_id)

        row = conn.execute(text("""
            SELECT report_id, name, report_data
            FROM public.report_history
            WHERE report_id = :report_id
        """), {
            "report_id": report_id
        }).mappings().one_or_none()

    if not row:
        raise ReportError("Report not found.")

    if row["report_data"] is None:
        raise ReportError("Legacy report has no archived data.")

    return dict(row)
