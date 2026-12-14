
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import text
from web.postgres_db import get_engine


class ReportError(Exception):
    pass


def serialize(value):

    if isinstance(value, Decimal):
        return str(value)

    if isinstance(value, date):
        return value.isoformat()

    if isinstance(value, dict):
        return {
            key: serialize(item)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [serialize(item) for item in value]

    return value


def get_period(period, start=None, end=None, today=None):

    today = today or date.today()

    if period == "daily":
        return today, today

    if period == "weekly":
        return today - timedelta(days=6), today

    if period == "monthly":
        return today.replace(day=1), today

    if period == "custom":

        try:
            start = date.fromisoformat(start)
            end = date.fromisoformat(end)

        except (ValueError, TypeError):
            raise ReportError("Gecersiz tarih formati.")

        if start > end:
            raise ReportError("Tarih araligi gecersiz.")

        if (end - start).days > 366:
            raise ReportError("Tarih araligi cok uzun.")

        return start, end

    raise ReportError("Gecersiz rapor donemi.")


def build_report(start, end, expiry_days=30):

    if type(start) is not date or type(end) is not date:
        raise ReportError("Gecersiz tarih.")

    if start > end or (end - start).days > 366:
        raise ReportError("Gecersiz tarih araligi.")

    if type(expiry_days) is not int:
        raise ReportError("Gecersiz SKT suresi.")

    if not 1 <= expiry_days <= 365:
        raise ReportError("Gecersiz SKT suresi.")

    today = date.today()

    params = {
        "start": start,
        "end": end,
        "today": today,
        "expiry_limit": today + timedelta(days=expiry_days)
    }

    with get_engine().connect() as conn:

        conn = conn.execution_options(
            isolation_level="REPEATABLE READ"
        )

        with conn.begin():

            conn.execute(text(
                "SET TRANSACTION READ ONLY"
            ))

            def one(sql):
                return dict(
                    conn.execute(
                        text(sql), params
                    ).mappings().one()
                )

            def many(sql):
                return [
                    dict(row)
                    for row in conn.execute(
                        text(sql), params
                    ).mappings().all()
                ]

            sales = one("""
                SELECT
                    COUNT(*) AS total_records,

                    COUNT(*) FILTER (
                        WHERE status = 'completed'
                    ) AS completed_sales,

                    COUNT(*) FILTER (
                        WHERE status = 'cancelled'
                    ) AS cancelled_sales,

                    COUNT(*) FILTER (
                        WHERE status = 'refunded'
                    ) AS refunded_sales,

                    COALESCE(SUM(total_amount) FILTER (
                        WHERE status = 'completed'
                    ), 0) AS revenue,

                    COALESCE(AVG(total_amount) FILTER (
                        WHERE status = 'completed'
                    ), 0) AS average_sale

                FROM public.sales

                WHERE sale_date >= CAST(:start AS date)
                  AND sale_date < CAST(:end AS date)
                      + INTERVAL '1 day'
            """)

            quantities = one("""
                SELECT COALESCE(SUM(si.quantity), 0)
                    AS total_quantity

                FROM public.sale_items si

                JOIN public.sales s
                    ON s.sale_id = si.sale_id

                WHERE s.status = 'completed'
                  AND s.sale_date >= CAST(:start AS date)
                  AND s.sale_date < CAST(:end AS date)
                      + INTERVAL '1 day'
            """)

            sales.update(quantities)

            payments = many("""
                SELECT
                    COALESCE(p.payment_method, 'unknown')
                        AS payment_method,

                    COUNT(*) AS sale_count,

                    COALESCE(SUM(s.total_amount), 0)
                        AS amount

                FROM public.sales s

                LEFT JOIN public.payments p
                    ON p.sale_id = s.sale_id

                WHERE s.status = 'completed'
                  AND s.sale_date >= CAST(:start AS date)
                  AND s.sale_date < CAST(:end AS date)
                      + INTERVAL '1 day'

                GROUP BY COALESCE(
                    p.payment_method, 'unknown'
                )

                ORDER BY amount DESC
            """)

            daily_sales = many("""
                SELECT
                    CAST(sale_date AS date) AS sale_day,
                    COUNT(*) AS sale_count,
                    SUM(total_amount) AS revenue

                FROM public.sales

                WHERE status = 'completed'
                  AND sale_date >= CAST(:start AS date)
                  AND sale_date < CAST(:end AS date)
                      + INTERVAL '1 day'

                GROUP BY CAST(sale_date AS date)
                ORDER BY sale_day
            """)

            top_products = many("""
                SELECT
                    p.product_id,
                    p.name AS product_name,
                    SUM(si.quantity) AS quantity,
                    SUM(si.line_total) AS revenue

                FROM public.sale_items si

                JOIN public.sales s
                    ON s.sale_id = si.sale_id

                JOIN public.products p
                    ON p.product_id = si.product_id

                WHERE s.status = 'completed'
                  AND s.sale_date >= CAST(:start AS date)
                  AND s.sale_date < CAST(:end AS date)
                      + INTERVAL '1 day'

                GROUP BY p.product_id, p.name

                ORDER BY quantity DESC, p.product_id

                LIMIT 10
            """)

            stock = one("""
                SELECT
                    COUNT(*) AS total_products,

                    COALESCE(SUM(stock_quantity), 0)
                        AS total_quantity,

                    COUNT(*) FILTER (
                        WHERE stock_quantity = 0
                    ) AS out_of_stock,

                    COUNT(*) FILTER (
                        WHERE stock_quantity <= min_stock_level
                    ) AS critical_stock,

                    COUNT(*) FILTER (
                        WHERE stock_quantity > min_stock_level
                          AND stock_quantity <=
                              min_stock_level * 2
                    ) AS low_stock,

                    COUNT(*) FILTER (
                        WHERE stock_quantity >
                              min_stock_level * 2
                    ) AS normal_stock,

                    COALESCE(SUM(stock_quantity * price), 0)
                        AS inventory_value

                FROM public.products

                WHERE is_active = TRUE
            """)

            stock_alerts = many("""
                SELECT
                    product_id,
                    name AS product_name,
                    stock_quantity,
                    min_stock_level,
                    category

                FROM public.products

                WHERE is_active = TRUE
                  AND stock_quantity <= min_stock_level * 2

                ORDER BY stock_quantity, product_id
            """)

            expiry = one("""
                SELECT

                    COUNT(*) FILTER (
                        WHERE expiry_date < :today
                    ) AS expired,

                    COUNT(*) FILTER (
                        WHERE expiry_date >= :today
                          AND expiry_date <= :expiry_limit
                    ) AS expiring_soon,

                    COUNT(*) FILTER (
                        WHERE expiry_date > :expiry_limit
                    ) AS safe,

                    COUNT(*) FILTER (
                        WHERE expiry_date IS NULL
                    ) AS unknown

                FROM public.products

                WHERE is_active = TRUE
            """)

            expiry_alerts = many("""
                SELECT
                    product_id,
                    name AS product_name,
                    stock_quantity,
                    expiry_date

                FROM public.products

                WHERE is_active = TRUE
                  AND expiry_date <= :expiry_limit

                ORDER BY expiry_date, product_id
            """)

            prescriptions = one("""
                SELECT

                    COUNT(*) AS total_prescriptions,

                    COUNT(*) FILTER (
                        WHERE prescription_status = 'completed'
                    ) AS completed,

                    COUNT(*) FILTER (
                        WHERE prescription_status = 'pending'
                    ) AS pending,

                    COUNT(*) FILTER (
                        WHERE prescription_status = 'cancelled'
                    ) AS cancelled,

                    COUNT(*) FILTER (
                        WHERE sgk_status = 'sgk_covered'
                    ) AS sgk_covered,

                    COUNT(*) FILTER (
                        WHERE sgk_status = 'private'
                    ) AS private

                FROM public.prescriptions

                WHERE prescription_date
                    BETWEEN :start AND :end
            """)

            prescription_finances = one("""
                SELECT

                    COALESCE(SUM(
                        pi.quantity * pi.unit_price
                    ), 0) AS medicine_value,

                    COALESCE(SUM(pi.sgk_covered_amount), 0)
                        AS sgk_covered_amount,

                    COALESCE(SUM(pi.patient_copay), 0)
                        AS patient_copay,

                    COALESCE(SUM(pi.price_difference), 0)
                        AS price_difference

                FROM public.prescription_items pi

                JOIN public.prescriptions p
                    ON p.prescription_id = pi.prescription_id

                WHERE p.prescription_status = 'completed'
                  AND p.prescription_date
                      BETWEEN :start AND :end
            """)

            personnel = many("""
                WITH sale_summary AS (

                    SELECT
                        user_id,
                        COUNT(*) AS sale_count,
                        SUM(total_amount) AS revenue

                    FROM public.sales

                    WHERE status = 'completed'
                      AND sale_date >= CAST(:start AS date)
                      AND sale_date < CAST(:end AS date)
                          + INTERVAL '1 day'

                    GROUP BY user_id

                ), prescription_summary AS (

                    SELECT
                        user_id,
                        COUNT(*) AS prescription_count,

                        COUNT(*) FILTER (
                            WHERE prescription_status = 'completed'
                        ) AS completed_prescriptions,

                        COUNT(*) FILTER (
                            WHERE prescription_status = 'pending'
                        ) AS pending_prescriptions,

                        COUNT(*) FILTER (
                            WHERE prescription_status = 'cancelled'
                        ) AS cancelled_prescriptions

                    FROM public.prescriptions

                    WHERE prescription_date
                        BETWEEN :start AND :end

                    GROUP BY user_id
                )

                SELECT
                    u.user_id,

                    CONCAT_WS(
                        ' ', u.first_name, u.last_name
                    ) AS user_name,

                    u.role,
                    u.is_active,

                    COALESCE(s.sale_count, 0) AS sale_count,
                    COALESCE(s.revenue, 0) AS revenue,

                    COALESCE(p.prescription_count, 0)
                        AS prescription_count,

                    COALESCE(p.completed_prescriptions, 0)
                        AS completed_prescriptions,

                    COALESCE(p.pending_prescriptions, 0)
                        AS pending_prescriptions,

                    COALESCE(p.cancelled_prescriptions, 0)
                        AS cancelled_prescriptions

                FROM public.users u

                LEFT JOIN sale_summary s
                    ON s.user_id = u.user_id

                LEFT JOIN prescription_summary p
                    ON p.user_id = u.user_id

                ORDER BY revenue DESC, u.user_id
            """)

    return serialize({
        "success": True,
        "start_date": start,
        "end_date": end,
        "snapshot_date": today,
        "expiry_days": expiry_days,
        "sales": sales,
        "payments": payments,
        "daily_sales": daily_sales,
        "top_products": top_products,
        "stock": stock,
        "stock_alerts": stock_alerts,
        "expiry": expiry,
        "expiry_alerts": expiry_alerts,
        "prescriptions": prescriptions,
        "prescription_finances": prescription_finances,
        "personnel": personnel,
        "sgk_simulation": True
    })
