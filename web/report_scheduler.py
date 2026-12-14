
import os
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from web.report_archive import archive_report
from web.settings_service import read_settings


TIMEZONE = ZoneInfo("Europe/Istanbul")

logger = logging.getLogger("report_scheduler")


def previous_period(report_type, today=None):

    today = today or datetime.now(TIMEZONE).date()

    if report_type == "weekly":

        current_monday = today - timedelta(
            days=today.weekday()
        )

        end = current_monday - timedelta(days=1)
        start = end - timedelta(days=6)

        return start, end

    if report_type == "monthly":

        end = today.replace(day=1) - timedelta(days=1)
        start = end.replace(day=1)

        return start, end

    raise ValueError("Invalid scheduled report type.")


def run_scheduled_report(report_type, user_id):

    setting_key = {
        "weekly": "weeklyReport",
        "monthly": "monthlyReport"
    }[report_type]

    settings = read_settings()

    if not settings[setting_key]:
        logger.info(
            "Scheduled report skipped: %s disabled",
            report_type
        )
        return {
            "success": True,
            "created": False,
            "skipped": True
        }


    start, end = previous_period(report_type)

    result = archive_report(
        user_id=user_id,
        report_type=report_type,
        start=start,
        end=end,
        source="scheduled",
        expiry_days=settings["expiryWarningDays"]
    )

    logger.info(
        "Report type=%s id=%s created=%s",
        report_type,
        result["report_id"],
        result["created"]
    )

    return result


def create_scheduler(user_id):

    scheduler = BlockingScheduler(
        timezone=TIMEZONE,
        job_defaults={
            "coalesce": True,
            "max_instances": 1,
            "misfire_grace_time": 3600
        }
    )

    scheduler.add_job(
        run_scheduled_report,
        CronTrigger(
            day_of_week="mon",
            hour=8,
            minute=0,
            timezone=TIMEZONE
        ),
        args=["weekly", user_id],
        id="weekly_management_report",
        replace_existing=True
    )

    scheduler.add_job(
        run_scheduled_report,
        CronTrigger(
            day=1,
            hour=8,
            minute=0,
            timezone=TIMEZONE
        ),
        args=["monthly", user_id],
        id="monthly_management_report",
        replace_existing=True
    )

    return scheduler


def main():

    if os.environ.get("ENABLE_REPORT_SCHEDULER") != "1":
        raise RuntimeError("Scheduler is disabled.")

    user_id = int(os.environ["REPORT_SCHEDULER_USER_ID"])

    if user_id <= 0:
        raise ValueError("Invalid scheduler user.")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s"
    )

    scheduler = create_scheduler(user_id)

    logger.info("Report scheduler started.")

    try:
        scheduler.start()

    except (KeyboardInterrupt, SystemExit):
        pass


if __name__ == "__main__":
    main()
