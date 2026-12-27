"""Idempotent demo dataset seeder for ephemeral Vercel preview deployments."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import crud
from app.config import Settings
from app.models import AlertSeverity, AlertType, Container, ReviewStatus, ShippingAgent, UserRole
from app.services.auth import hash_password


def _seed_demo_users(session: Session, settings: Settings) -> None:
    sample_users = [
        ("finance@example.com", "Muhammad Riaz", UserRole.FINANCE.value),
        ("viewer@example.com", "Read Only Viewer", UserRole.VIEWER.value),
    ]
    for email, full_name, role in sample_users:
        if crud.get_user_by_email(session, email) is not None:
            continue
        crud.create_user(
            session,
            {
                "email": email,
                "full_name": full_name,
                "password_hash": hash_password(settings.admin_password),
                "role": role,
                "is_active": True,
            },
        )


def _seed_agents(session: Session, now: datetime) -> dict[str, ShippingAgent]:
    specs = [
        ("Maya Chen", "agent-a@example.com", "OceanLink Logistics", "Maersk", 12),
        ("Liam Patel", "agent-b@example.com", "HarborWave Clearing", "Hapag-Lloyd", 18),
        ("Sofia Reyes", "agent-c@example.com", "BlueStar Maritime", "CMA CGM", 6),
    ]
    agents: dict[str, ShippingAgent] = {}
    for name, email, company, line, hours_ago in specs:
        existing = crud.get_agent_by_email(session, email)
        if existing is None:
            existing = crud.create_agent(
                session,
                {
                    "name": name,
                    "email": email,
                    "company": company,
                    "shipping_line": line,
                    "last_emailed_at": now - timedelta(hours=hours_ago),
                    "is_active": True,
                },
            )
        agents[email] = existing
    return agents


def _seed_containers(
    session: Session,
    agents: dict[str, ShippingAgent],
    today: date,
    now: datetime,
) -> dict[str, Container]:
    specs = [
        (
            "MSKU1234567",
            "BL-9001",
            "Maersk",
            "agent-a@example.com",
            "MSC Orion",
            "China",
            3,
            "In Transit",
            0.94,
        ),
        (
            "HLXU7654321",
            "BL-9002",
            "Hapag-Lloyd",
            "agent-b@example.com",
            "Hapag Express",
            "India",
            6,
            "In Transit",
            0.92,
        ),
        (
            "CMAU9876543",
            "BL-9003",
            "CMA CGM",
            "agent-c@example.com",
            "CMA CGM Belem",
            "China",
            5,
            "Approaching Port",
            0.91,
        ),
        (
            "EGSU5678901",
            "BL-9004",
            "Evergreen",
            "agent-a@example.com",
            "Evergreen Star",
            "Europe",
            10,
            "In Transit",
            0.89,
        ),
        (
            "MSKU2468135",
            "BL-9005",
            "Maersk",
            "agent-a@example.com",
            "MSC Titan",
            "China",
            8,
            "In Transit",
            0.95,
        ),
        (
            "HLXU1357911",
            "BL-9006",
            "Hapag-Lloyd",
            "agent-b@example.com",
            "Hapag Lion",
            "India",
            0,
            "At Port",
            0.97,
        ),
        (
            "CMAU1122334",
            "BL-9007",
            "CMA CGM",
            "agent-c@example.com",
            "CMA CGM Vasco",
            "Europe",
            2,
            "Approaching Port",
            0.90,
        ),
        (
            "EGSU9988776",
            "BL-9008",
            "Evergreen",
            "agent-b@example.com",
            "Evergreen Grace",
            "China",
            14,
            "Delayed",
            0.86,
        ),
        (
            "MSKU5566778",
            "BL-9009",
            "Maersk",
            "agent-a@example.com",
            "MSC Sophia",
            "India",
            -3,
            "Delivered",
            0.98,
        ),
        (
            "HLXU4433221",
            "BL-9010",
            "Hapag-Lloyd",
            "agent-b@example.com",
            "Hapag Spirit",
            "Europe",
            18,
            "Pending",
            None,
        ),
    ]
    created: dict[str, Container] = {}
    for cno, bl, line, a_email, vessel, origin, eta_offset, st, conf in specs:
        container = crud.create_container(
            session,
            {
                "container_no": cno,
                "bl_no": bl,
                "shipping_line": line,
                "agent_email": a_email,
                "agent_id": agents[a_email].id,
                "vessel": vessel,
                "origin": origin,
                "eta": today + timedelta(days=eta_offset),
                "status": st,
                "confidence": Decimal(f"{conf:.2f}") if conf is not None else None,
                "last_checked": now - timedelta(hours=4),
                "last_emailed": now - timedelta(hours=18),
                "notes": "Demo shipment seeded for preview environment.",
            },
        )
        created[cno] = container
    return created


def _seed_alerts_and_reviews(
    session: Session,
    containers: dict[str, Container],
    today: date,
) -> None:
    alerts = [
        (
            "CMAU9876543",
            AlertType.APPROACHING_PORT.value,
            AlertSeverity.WARNING.value,
            "CMAU9876543 is approaching Matadi in 5 days",
        ),
        (
            "HLXU1357911",
            AlertType.ARRIVED_AT_PORT.value,
            AlertSeverity.INFO.value,
            "HLXU1357911 arrived at Matadi Port",
        ),
        (
            "EGSU9988776",
            AlertType.DELAYED.value,
            AlertSeverity.CRITICAL.value,
            "EGSU9988776 is delayed by 4 days",
        ),
        (
            "MSKU1234567",
            AlertType.IN_TRANSIT.value,
            AlertSeverity.INFO.value,
            "MSKU1234567 is now in transit",
        ),
    ]
    for code, a_type, severity, msg in alerts:
        crud.create_alert(
            session,
            {
                "container_id": containers[code].id,
                "alert_type": a_type,
                "severity": severity,
                "message": msg,
            },
        )

    crud.create_review_item(
        session,
        {
            "container_id": containers["EGSU5678901"].id,
            "proposed_status": "Delayed",
            "proposed_eta": today + timedelta(days=29),
            "proposed_notes": "Carrier mentioned possible congestion rollover",
            "confidence": Decimal("0.62"),
            "reason": "low_confidence,eta_jump_gt_14d",
            "status": ReviewStatus.PENDING.value,
        },
    )
    crud.create_review_item(
        session,
        {
            "container_id": containers["MSKU5566778"].id,
            "proposed_status": "In Transit",
            "proposed_eta": today + timedelta(days=4),
            "proposed_notes": "Quoted thread attempted status regression",
            "confidence": Decimal("0.88"),
            "reason": "invalid_status_transition",
            "status": ReviewStatus.PENDING.value,
        },
    )


def seed_demo_dataset_if_empty(session: Session, settings: Settings) -> bool:
    """Populate realistic preview data once when the containers table is empty."""
    active_count = int(
        session.scalar(select(func.count(Container.id)).where(Container.deleted_at.is_(None))) or 0
    )
    if active_count > 0:
        return False
    today = date.today()
    now = datetime.now(UTC)
    _seed_demo_users(session, settings)
    agents = _seed_agents(session, now)
    containers = _seed_containers(session, agents, today, now)
    _seed_alerts_and_reviews(session, containers, today)
    crud.upsert_system_state(
        session,
        "worker_last_heartbeat",
        {"timestamp": now.isoformat()},
        updated_by="demo_seed",
    )
    session.commit()
    return True
