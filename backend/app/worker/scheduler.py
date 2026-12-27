"""APScheduler background worker managing periodic sheet sync and outbound agent jobs."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings
from app.database import create_session_factory, get_engine
from app.dependencies import get_email_provider, get_llm_provider, get_sheet_provider
from app.logging_config import configure_logging
from app.models import SystemState, utc_now
from app.providers.base import EmailProvider, LLMProvider, SheetProvider
from app.providers.mocks import RuleBasedMockLLMProvider
from app.services.daily_summary import send_daily_summary_email
from app.services.inbound_agent import run_inbound_agent
from app.services.outbound_agent import run_outbound_agent
from app.services.review_queue import make_validation_update_handler
from app.services.sheet_sync import sync_sheet_and_db

logger = logging.getLogger(__name__)
_SHEET_SYNC_LOCK_ID = 700_001
_OUTBOUND_AGENT_LOCK_ID = 700_002
_INBOUND_AGENT_LOCK_ID = 700_003
_DAILY_SUMMARY_LOCK_ID = 700_004


def is_agent_paused(session: Session) -> bool:
    """Return True when the admin pause switch is enabled in `system_state`."""
    flag = session.get(SystemState, "agent_paused")
    if flag is None or not flag.value:
        return False
    return bool(flag.value.get("paused", False))


def record_heartbeat(session: Session) -> None:
    """Update worker heartbeat timestamp in `system_state`."""
    state = session.get(SystemState, "worker_last_heartbeat")
    payload = {"timestamp": utc_now().isoformat()}
    if state is None:
        session.add(SystemState(key="worker_last_heartbeat", value=payload, updated_by="worker"))
    else:
        state.value = payload
        state.updated_by = "worker"
    session.commit()


@contextmanager
def _advisory_lock(session: Session, lock_id: int) -> Iterator[bool]:
    # WHY: Prevent overlapping job runs across multiple worker containers on PostgreSQL;
    # SQLite tests run single-process so they always acquire immediately.
    bind = session.get_bind()
    if bind.dialect.name != "postgresql":
        yield True
        return
    acquired = bool(
        session.execute(text("SELECT pg_try_advisory_lock(:id)"), {"id": lock_id}).scalar()
    )
    try:
        yield acquired
    finally:
        if acquired:
            session.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": lock_id})
            session.commit()


def run_scheduled_sheet_sync(
    session_factory: sessionmaker[Session],
    sheet_provider: SheetProvider,
) -> None:
    """Scheduled callback executing one two-way sheet sync cycle."""
    with session_factory() as session:
        try:
            record_heartbeat(session)
            if is_agent_paused(session):
                logger.info("Sheet sync skipped: agent paused")
                return
            with _advisory_lock(session, _SHEET_SYNC_LOCK_ID) as acquired:
                if not acquired:
                    logger.info("Sheet sync skipped: lock held by another worker")
                    return
                summary = sync_sheet_and_db(session, sheet_provider)
                logger.info("Sheet sync complete", extra=summary.model_dump())
        except Exception:
            session.rollback()
            logger.exception("Scheduled sheet sync failed")


def run_scheduled_outbound_agent(
    session_factory: sessionmaker[Session],
    email_provider: EmailProvider,
    settings: Settings,
) -> None:
    """Scheduled callback executing one outbound agent cycle."""
    with session_factory() as session:
        try:
            record_heartbeat(session)
            if is_agent_paused(session):
                logger.info("Outbound agent skipped: agent paused")
                return
            with _advisory_lock(session, _OUTBOUND_AGENT_LOCK_ID) as acquired:
                if not acquired:
                    logger.info("Outbound agent skipped: lock held by another worker")
                    return
                summary = run_outbound_agent(session, email_provider, settings=settings)
                logger.info(
                    "Outbound agent complete",
                    extra=summary.model_dump(exclude={"sent_previews"}),
                )
        except Exception:
            session.rollback()
            logger.exception("Scheduled outbound agent failed")


def run_scheduled_inbound_agent(
    session_factory: sessionmaker[Session],
    email_provider: EmailProvider,
    llm_provider: LLMProvider,
    settings: Settings,
) -> None:
    """Scheduled callback executing one inbound inbox polling cycle."""
    with session_factory() as session:
        try:
            record_heartbeat(session)
            if is_agent_paused(session):
                logger.info("Inbound agent skipped: agent paused")
                return
            with _advisory_lock(session, _INBOUND_AGENT_LOCK_ID) as acquired:
                if not acquired:
                    logger.info("Inbound agent skipped: lock held by another worker")
                    return
                summary = run_inbound_agent(
                    session,
                    email_provider,
                    llm_provider,
                    max_results=settings.inbound_max_messages_per_poll,
                    update_handler=make_validation_update_handler(settings),
                )
                logger.info(
                    "Inbound agent complete",
                    extra=summary.model_dump(exclude={"processed"}),
                )
        except Exception:
            session.rollback()
            logger.exception("Scheduled inbound agent failed")


def run_scheduled_daily_summary(
    session_factory: sessionmaker[Session],
    email_provider: EmailProvider,
    settings: Settings,
) -> None:
    """Scheduled cron callback sending the daily operations digest email."""
    with session_factory() as session:
        try:
            record_heartbeat(session)
            if is_agent_paused(session):
                logger.info("Daily summary skipped: agent paused")
                return
            with _advisory_lock(session, _DAILY_SUMMARY_LOCK_ID) as acquired:
                if not acquired:
                    logger.info("Daily summary skipped: lock held by another worker")
                    return
                result = send_daily_summary_email(session, email_provider, settings=settings)
                logger.info("Daily summary sent", extra=result.model_dump())
        except Exception:
            session.rollback()
            logger.exception("Scheduled daily summary failed")


def build_scheduler(
    session_factory: sessionmaker[Session],
    sheet_provider: SheetProvider,
    email_provider: EmailProvider,
    settings: Settings,
    llm_provider: LLMProvider | None = None,
) -> BlockingScheduler:
    """Construct the UTC APScheduler instance with non-overlapping interval & cron jobs."""
    active_llm = llm_provider or RuleBasedMockLLMProvider()
    scheduler = BlockingScheduler(
        timezone="UTC",
        job_defaults={"coalesce": True, "max_instances": 1},
    )
    scheduler.add_job(
        run_scheduled_sheet_sync,
        trigger=IntervalTrigger(seconds=settings.sheet_sync_interval_seconds),
        id="sheet_sync",
        args=[session_factory, sheet_provider],
        replace_existing=True,
    )
    scheduler.add_job(
        run_scheduled_outbound_agent,
        trigger=IntervalTrigger(minutes=settings.outbound_interval_minutes),
        id="outbound_agent",
        args=[session_factory, email_provider, settings],
        replace_existing=True,
    )
    scheduler.add_job(
        run_scheduled_inbound_agent,
        trigger=IntervalTrigger(seconds=settings.inbox_poll_interval_seconds),
        id="inbound_agent",
        args=[session_factory, email_provider, active_llm, settings],
        replace_existing=True,
    )
    scheduler.add_job(
        run_scheduled_daily_summary,
        trigger=CronTrigger(
            hour=settings.daily_summary_hour_utc,
            minute=settings.daily_summary_minute_utc,
            timezone="UTC",
        ),
        id="daily_summary",
        args=[session_factory, email_provider, settings],
        replace_existing=True,
    )
    return scheduler


def start_scheduler() -> None:
    """Initialize structured logging, providers, and run the blocking scheduler."""
    settings = get_settings()
    configure_logging(settings.log_level, json_format=settings.log_json)
    session_factory = create_session_factory(get_engine())
    scheduler = build_scheduler(
        session_factory,
        get_sheet_provider(),
        get_email_provider(),
        settings,
        llm_provider=get_llm_provider(),
    )
    logger.info("APScheduler worker starting", extra={"dry_run": settings.dry_run})
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        scheduler.shutdown(wait=False)
        logger.info("APScheduler worker stopped")
