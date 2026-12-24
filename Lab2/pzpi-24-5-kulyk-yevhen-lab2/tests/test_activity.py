"""Тести відключень, сеансів роботи джерел і подій."""

from tests.conftest import API

STARTED_AT = "2026-12-20T10:00:00Z"
ENDED_AT = "2026-12-20T13:30:00Z"


def create_outage(owner, site_id, **changes):
    data = {"started_at": STARTED_AT, **changes}
    return owner.post(f"{API}/sites/{site_id}/outages", json=data)


def create_session(owner, source_id, **changes):
    data = {"kind": "control_test", "started_at": STARTED_AT, **changes}
    return owner.post(f"{API}/sources/{source_id}/sessions", json=data)


def test_outage_lifecycle_creates_events(owner, site_id):
    outage = create_outage(owner, site_id).json()
    assert create_outage(owner, site_id).json()["error"]["code"] == "outage_already_active"
    path = f"{API}/outages/{outage['id']}"
    assert owner.patch(path, json={"ended_at": ENDED_AT}).status_code == 200
    assert owner.patch(path, json={"note": "Планове"}).json()["ended_at"] is not None
    events = owner.get(f"{API}/sites/{site_id}/events").json()["items"]
    assert [event["type"] for event in events] == ["outage_ended", "outage_started"]


def test_past_outage_does_not_create_event(owner, site_id):
    assert create_outage(owner, site_id, ended_at=ENDED_AT).status_code == 201
    assert owner.get(f"{API}/sites/{site_id}/events").json()["total"] == 0


def test_period_must_be_positive(owner, site_id, source_id):
    outage = create_outage(owner, site_id, ended_at="2026-12-20T09:00:00Z")
    session = create_session(owner, source_id, ended_at=STARTED_AT)
    for response in (outage, session):
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_period"


def test_source_has_one_active_session(owner, source_id):
    session = create_session(owner, source_id, is_fully_charged=True).json()
    response = create_session(owner, source_id)
    assert response.json()["error"]["code"] == "session_already_active"
    path = f"{API}/sessions/{session['id']}"
    updated = owner.patch(path, json={"ended_at": ENDED_AT, "is_full_discharge": True}).json()
    assert updated["is_fully_charged"] and updated["is_full_discharge"]
    assert create_session(owner, source_id).status_code == 201


def test_session_is_linked_only_to_suitable_outage(owner, site_id, source_id):
    outage_id = create_outage(owner, site_id).json()["id"]
    mismatch = create_session(owner, source_id, outage_id=outage_id)
    assert mismatch.json()["error"]["code"] == "outage_kind_mismatch"

    other_site = owner.post(f"{API}/sites", json={"name": "Офіс"}).json()["id"]
    foreign_id = create_outage(owner, other_site).json()["id"]
    foreign = create_session(owner, source_id, kind="outage", outage_id=foreign_id)
    assert foreign.json()["error"]["code"] == "invalid_reference"

    linked = create_session(owner, source_id, kind="outage", outage_id=outage_id)
    assert linked.json()["outage_id"] == outage_id


def test_site_deletion_removes_dependent_data(
    client, owner, site_id, source_id, device, device_headers
):
    appliance = owner.post(
        f"{API}/sites/{site_id}/appliances", json={"name": "Лампа", "power_w": 5}
    ).json()
    items = [{"appliance_id": appliance["id"], "duration_minutes": 60}]
    owner.post(f"{API}/sites/{site_id}/load-profiles", json={"name": "Вечір", "items": items})
    create_session(owner, source_id)
    assert owner.delete(f"{API}/sites/{site_id}").status_code == 204
    assert owner.get(f"{API}/sources/{source_id}").status_code == 404
    batch = {"boot_id": "00000000-0000-0000-0000-000000000001", "records": []}
    response = client.post(f"{API}/measurements/batch", json=batch, headers=device_headers)
    assert response.status_code == 401


def test_health_checks_database(client):
    assert client.get("/health").json() == {"status": "ok"}
