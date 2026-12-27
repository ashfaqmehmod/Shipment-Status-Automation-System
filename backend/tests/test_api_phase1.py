"""Phase 1 HTTP API tests for health, containers CRUD, audit history, and sync."""

from fastapi.testclient import TestClient

from app.providers.mocks import InMemorySheetProvider


def test_health_endpoint_returns_ok(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "connected"}


def test_container_crud_and_soft_delete_lifecycle(client: TestClient) -> None:
    create_resp = client.post(
        "/api/containers",
        json={
            "container_no": "msku5551112",
            "bl_no": "BL-777",
            "status": "In Transit",
            "eta": "2027-01-10",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    assert created["container_no"] == "MSKU5551112"
    container_id = created["id"]

    duplicate_resp = client.post(
        "/api/containers",
        json={"container_no": "MSKU5551112"},
    )
    assert duplicate_resp.status_code == 409

    patch_resp = client.patch(
        f"/api/containers/{container_id}",
        json={"status": "Approaching Port", "notes": "Pilot booked"},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["status"] == "Approaching Port"

    audit_resp = client.get(f"/api/containers/{container_id}/audit")
    assert audit_resp.status_code == 200
    fields = {entry["field_name"] for entry in audit_resp.json()}
    assert {"created", "status", "notes"}.issubset(fields)

    delete_resp = client.delete(f"/api/containers/{container_id}")
    assert delete_resp.status_code == 204

    get_deleted_resp = client.get(f"/api/containers/{container_id}")
    assert get_deleted_resp.status_code == 404


def test_manual_sync_endpoint_propagates_db_to_sheet(
    client: TestClient,
    sheet_provider: InMemorySheetProvider,
) -> None:
    resp = client.post(
        "/api/containers",
        json={"container_no": "ZIMU2223334", "bl_no": "BL-333", "status": "Pending"},
    )
    assert resp.status_code == 201

    sync_resp = client.post("/api/containers/sync")
    assert sync_resp.status_code == 200
    assert sync_resp.json()["appended_to_sheet"] == 1

    found = sheet_provider.get_row_by_container("ZIMU2223334")
    assert found is not None
    assert found[1].bl_no == "BL-333"
