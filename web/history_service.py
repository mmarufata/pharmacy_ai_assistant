
from sqlalchemy import text
from web.postgres_db import get_engine


def serialize_rows(rows):

    result = []

    for row in rows:

        item = dict(row)

        if item.get("created_at") is not None:
            item["created_at"] = item["created_at"].isoformat(
                sep=" ", timespec="seconds"
            )

        result.append(item)

    return result


def list_audit_history(current_user, page=1, limit=100):

    if current_user["role"] != "admin":
        raise PermissionError("Administrator access required.")

    offset = (page - 1) * limit

    with get_engine().connect() as conn:

        stats = conn.execute(text("""
            SELECT
                COUNT(*) AS total,
                COUNT(*) FILTER (
                    WHERE created_at >= CURRENT_DATE
                    AND created_at < CURRENT_DATE + INTERVAL '1 day'
                ) AS today,
                COUNT(*) FILTER (
                    WHERE action_type = 'unauthorized_access'
                    OR action_type LIKE '%blocked%'
                ) AS security_alerts
            FROM public.audit_logs
        """)).mappings().one()

        rows = conn.execute(text("""
            SELECT
                a.log_id,
                a.user_id,
                a.action_type,
                a.action_description,
                a.created_at,
                COALESCE(
                    NULLIF(CONCAT_WS(
                        ' ', u.first_name, u.last_name
                    ), ''),
                    'System'
                ) AS user_name,
                u.role
            FROM public.audit_logs a
            LEFT JOIN public.users u
                ON u.user_id = a.user_id
            ORDER BY a.created_at DESC, a.log_id DESC
            LIMIT :limit OFFSET :offset
        """), {
            "limit": limit,
            "offset": offset
        }).mappings().all()

        return {
            "success": True,
            "logs": serialize_rows(rows),
            "stats": dict(stats),
            "page": page,
            "limit": limit
        }


def list_query_history(current_user, page=1, limit=100):

    view_all = current_user["role"] == "admin"

    params = {
        "view_all": view_all,
        "user_id": current_user["user_id"],
        "limit": limit,
        "offset": (page - 1) * limit
    }

    with get_engine().connect() as conn:

        total = conn.execute(text("""
            SELECT COUNT(*)
            FROM public.query_history
            WHERE (:view_all OR user_id = :user_id)
        """), params).scalar_one()

        rows = conn.execute(text("""
            SELECT
                q.query_id,
                q.user_id,
                q.question,
                q.query_status,
                q.created_at,
                q.execution_time_ms,
                CONCAT_WS(
                    ' ', u.first_name, u.last_name
                ) AS user_name
            FROM public.query_history q
            JOIN public.users u
                ON u.user_id = q.user_id
            WHERE (:view_all OR q.user_id = :user_id)
            ORDER BY q.created_at DESC, q.query_id DESC
            LIMIT :limit OFFSET :offset
        """), params).mappings().all()

        return {
            "success": True,
            "queries": serialize_rows(rows),
            "total": total,
            "page": page,
            "limit": limit
        }
