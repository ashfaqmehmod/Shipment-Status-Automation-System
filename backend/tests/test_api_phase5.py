"""Phase 5 API tests: JWT auth, RBAC matrix, dashboard, export, agents, and live visibility."""

from datetime import date, timedelta
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy.orm import Session

from app.models import UserRole
from app.providers.mocks import InMemoryEmailProvider, InMemorySheetProvider
from app.schemas import InboundEmail, SheetRow
from tests.conftest import make_auth_headers


def test_login_me_and_unauthenticated_rejection(
    unauthenticated_client: TestClient,
    db_session: Session,
) -> None:
    make_auth_headers(
        db_session,
        email="login@example.com",
        role=UserRole.FINANCE,
        full_name="Finance User",
        password="CorrectPassword99!",
    )

    assert unauthenticated_client.get("/api/dashboard/overview").status_code == 401
    bad_login = unauthenticated_client.post(
        "/api/auth/login",
        json={"email": "login@example.com", "password": "wrong"},
    )
    assert bad_login.status_code == 401

    ok_login = unauthenticated_client.post(
        "/api/auth/login",
        json={"email": "login@example.com", "password": "CorrectPassword99!"},
    )
    assert ok_login.status_code == 200
    token = ok_login.json()["access_token"]
    me_resp = unauthenticated_client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["role"] == "finance"


def test_rbac_matrix_viewer_finance_admin(
    unauthenticated_client: TestClient,
    db_session: Session,
) -> None:
    admin_hdr = make_auth_headers(db_session, email="a@example.com", role=UserRole.ADMIN)
    finance_hdr = make_auth_headers(db_session, email="f@example.com", role=UserRole.FINANCE)
    viewer_hdr = make_auth_headers(db_session, email="v@example.com", role=UserRole.VIEWER)

    # Admin creates container & agent
    c_resp = unauthenticated_client.post(
        "/api/containers",
        json={"container_no": "MSKU5000001", "shipping_line": "Maersk", "status": "In Transit"},
        headers=admin_hdr,
    )
    assert c_resp.status_code == 201
    ag_resp = unauthenticated_client.post(
        "/api/agents",
        json={"name": "Ocean Desk", "email": "desk@example.com", "shipping_line": "Maersk"},
        headers=admin_hdr,
    )
    assert ag_resp.status_code == 201

    # Viewer: read-only, no export, no mutating actions
    assert (
        unauthenticated_client.get("/api/dashboard/overview", headers=viewer_hdr).status_code == 200
    )
    assert unauthenticated_client.get("/api/containers", headers=viewer_hdr).status_code == 200
    assert (
        unauthenticated_client.get(
            "/api/containers/export?format=csv", headers=viewer_hdr
        ).status_code
        == 403
    )
    assert (
        unauthenticated_client.post(
            "/api/containers", json={"container_no": "NOPE0000001"}, headers=viewer_hdr
        ).status_code
        == 403
    )
    assert (
        unauthenticated_client.post("/api/system/pause", json={}, headers=viewer_hdr).status_code
        == 403
    )

    # Finance: read-only + CSV & Excel export, no mutating actions
    csv_resp = unauthenticated_client.get("/api/containers/export?format=csv", headers=finance_hdr)
    assert csv_resp.status_code == 200
    assert "MSKU5000001" in csv_resp.text

    xlsx_resp = unauthenticated_client.get(
        "/api/containers/export?format=xlsx", headers=finance_hdr
    )
    assert xlsx_resp.status_code == 200
    wb = load_workbook(BytesIO(xlsx_resp.content))
    assert wb["Containers"]["A2"].value == "MSKU5000001"
    assert (
        unauthenticated_client.post(
            "/api/containers", json={"container_no": "NOPE0000002"}, headers=finance_hdr
        ).status_code
        == 403
    )
    assert (
        unauthenticated_client.post("/api/system/pause", json={}, headers=finance_hdr).status_code
        == 403
    )

    # Admin can pause and resume automation
    assert (
        unauthenticated_client.post(
            "/api/system/pause", json={"reason": "maintenance"}, headers=admin_hdr
        ).json()["agent_paused"]
        is True
    )
    assert (
        unauthenticated_client.post("/api/system/resume", headers=admin_hdr).json()["agent_paused"]
        is False
    )


def test_dashboard_search_filter_and_live_visibility(
    client: TestClient,
    sheet_provider: InMemorySheetProvider,
    email_provider: InMemoryEmailProvider,
) -> None:
    today = date.today()
    sheet_provider.seed_row(
        SheetRow(
            container_no="CMAU5000010",
            bl_no="BL-LIVE-1",
            shipping_line="CMA CGM",
            vessel="MV Belem",
            origin="China",
            eta=today + timedelta(days=4),
            status="Approaching Port",
        )
    )
    sync_resp = client.post("/api/containers/sync")
    assert sync_resp.status_code == 200

    # Sheet change is immediately visible via dashboard and search API
    overview = client.get("/api/dashboard/overview").json()
    assert overview["total_containers"] == 1
    assert overview["approaching_port"] == 1
    assert len(overview["upcoming_arrivals"]) == 1
    assert overview["port_status"]["expected_next_7_days"] == 1

    search_resp = client.get("/api/containers?search=Belem")
    assert search_resp.status_code == 200
    assert search_resp.json()[0]["container_no"] == "CMAU5000010"

    # Incoming email updates status & surfaces alert immediately
    email_provider.seed_inbound_email(
        InboundEmail(
            provider_message_id="live-in-1",
            from_email="ops@example.com",
            to_email="logistics@example.com",
            subject="CMAU5000010 arrival",
            body_text=f"CMAU5000010 arrived at port, ETA {today.isoformat()}.",
        )
    )
    poll_resp = client.post("/api/inbound/poll")
    assert poll_resp.status_code == 200

    updated_overview = client.get("/api/dashboard/overview").json()
    assert updated_overview["at_port"] == 1
    assert updated_overview["unread_alerts_count"] >= 1
    alerts = client.get("/api/alerts?unread_only=true").json()
    assert any(a["alert_type"] == "arrived_at_port" for a in alerts)
