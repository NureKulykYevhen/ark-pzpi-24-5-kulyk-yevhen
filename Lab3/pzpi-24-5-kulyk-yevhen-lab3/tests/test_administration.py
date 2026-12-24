"""Тести функцій адміністрування."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.orm import Session

from app import scheduler
from app.database import get_engine
from app.services import backups, certificates
from tests.conftest import API, PASSWORD
from tests.helpers import now, send_records

ADMIN = f"{API}/admin"
SOURCE = {
    "name": "Друге джерело",
    "nominal_energy_wh": 74,
    "usable_energy_wh": 60,
    "output_voltage_v": 5,
}


def audit_actions(admin):
    return [item["action"] for item in admin.get(f"{ADMIN}/audit-log").json()["items"]]


def find_user_id(admin, name):
    return admin.get(f"{ADMIN}/users", params={"query": name}).json()["items"][0]["id"]


def test_roles_separate_administration(owner, data_admin, system_admin):
    data_path, system_path = f"{ADMIN}/settings", f"{ADMIN}/users"
    assert owner.get(data_path).json()["error"]["code"] == "admin_required"
    assert owner.get(system_path).status_code == 403
    assert data_admin.get(data_path).status_code == 200
    assert data_admin.get(system_path).status_code == 403
    assert system_admin.get(system_path).status_code == 200
    assert system_admin.get(data_path).status_code == 403


def test_blocking_ends_sessions_and_is_audited(client, owner, system_admin):
    path = f"{ADMIN}/users/{find_user_id(system_admin, 'owner')}"
    assert system_admin.patch(path, json={"is_active": False}).json()["is_active"] is False
    assert owner.get(f"{API}/users/me").status_code == 401
    credentials = {"email": "owner@example.com", "password": PASSWORD}
    assert client.post(f"{API}/auth/login", json=credentials).status_code == 401
    system_admin.patch(path, json={"is_active": True})
    # Розблокування не відновлює завершених сеансів.
    assert owner.get(f"{API}/users/me").status_code == 401
    assert client.post(f"{API}/auth/login", json=credentials).status_code == 200
    assert audit_actions(system_admin)[:4] == [
        "login_succeeded",
        "user_changed",
        "login_failed",
        "user_changed",
    ]


def test_admin_cannot_change_own_access(system_admin):
    path = f"{ADMIN}/users/{find_user_id(system_admin, 'system_admin')}"
    for data in ({"is_active": False}, {"system_role": "user"}):
        assert system_admin.patch(path, json=data).json()["error"]["code"] == "own_account"


def test_setting_changes_forecast_and_respects_limits(owner, source_id, data_admin):
    path = f"{ADMIN}/settings/default_energy_uncertainty"
    assert data_admin.patch(path, json={"value": 5}).status_code == 422
    assert data_admin.patch(f"{ADMIN}/settings/unknown", json={"value": 1}).status_code == 404
    data = {"power_w": 10, "power_uncertainty": 0}
    try:
        assert data_admin.patch(path, json={"value": 0.3}).json()["value"] == 0.3
        result = owner.post(f"{API}/sources/{source_id}/forecasts", json=data).json()
        assert result["relative_uncertainty"] == pytest.approx(0.3)
    finally:
        data_admin.patch(path, json={"value": 0.2})


def test_tariff_limits_number_of_sources(owner, site_id, source_id, system_admin):
    path = f"{API}/sites/{site_id}/sources"
    assert owner.post(path, json=SOURCE).json()["error"]["code"] == "source_limit_reached"
    user_path = f"{ADMIN}/users/{find_user_id(system_admin, 'owner')}"
    assert system_admin.patch(user_path, json={"tariff_code": "vip"}).status_code == 422
    system_admin.patch(user_path, json={"tariff_code": "premium"})
    assert owner.post(path, json=SOURCE).status_code == 201


@pytest.mark.parametrize("data_format", ["csv", "json"])
def test_catalog_export_can_be_imported(owner, data_admin, data_format):
    params = {"format": data_format}
    exported = data_admin.get(f"{ADMIN}/appliance-types/export", params=params).text
    path = f"{ADMIN}/appliance-types/import"
    result = data_admin.post(path, params=params, content=exported.encode()).json()
    assert result == {"created": 0, "updated": 4}
    assert len(owner.get(f"{API}/appliance-types").json()) == 4


def test_invalid_import_changes_nothing(owner, data_admin):
    before = owner.get(f"{API}/appliance-types").json()
    items = [{**before[0], "power_w": 1}, {**before[1], "power_w": -1}]
    path = f"{ADMIN}/appliance-types/import"
    response = data_admin.post(path, params={"format": "json"}, content=json.dumps(items))
    assert response.json()["error"]["code"] == "invalid_import"
    assert owner.get(f"{API}/appliance-types").json() == before


def test_backup_restores_data_and_keeps_audit_log(client, owner, site_id, system_admin):
    created = system_admin.post(f"{ADMIN}/backups")
    assert created.status_code == 201
    name = created.json()["name"]
    owner.patch(f"{API}/sites/{site_id}", json={"name": "Змінена назва"})
    owner.post(f"{API}/sites", json={"name": "Зайвий об'єкт"})

    assert system_admin.post(f"{ADMIN}/backups/{name}/restore").status_code == 200
    # Сеанси не входять до копії, тому потрібно ввійти знову.
    assert owner.get(f"{API}/sites").status_code == 401
    credentials = {"email": "owner@example.com", "password": PASSWORD}
    token = client.post(f"{API}/auth/login", json=credentials).json()["access_token"]
    sites = client.get(f"{API}/sites", headers={"Authorization": f"Bearer {token}"}).json()
    assert [site["name"] for site in sites["items"]] == ["Оселя"]
    credentials["email"] = "system_admin@example.com"
    token = client.post(f"{API}/auth/login", json=credentials).json()["access_token"]
    client.headers["Authorization"] = f"Bearer {token}"
    actions = audit_actions(client)
    assert "backup_restored" in actions and "backup_created" in actions


def test_backup_name_cannot_leave_directory(system_admin):
    for name in ("..%2Fserver.key", "missing.dump"):
        assert system_admin.get(f"{ADMIN}/backups/{name}").status_code == 404


def test_scheduler_creates_backup_only_when_due(system_admin):
    for copy in backups.list_backups():
        backups.get_path(copy.name).unlink()
    scheduler.run_due_jobs()
    scheduler.run_due_jobs()
    assert len(system_admin.get(f"{ADMIN}/backups").json()) == 1


def test_failed_restore_keeps_data(owner, site_id, system_admin):
    name = system_admin.post(f"{ADMIN}/backups").json()["name"]
    path = backups.get_path(name)
    path.write_bytes(path.read_bytes()[:2000])
    response = system_admin.post(f"{ADMIN}/backups/{name}/restore")
    path.unlink()
    assert response.json()["error"]["code"] == "backup_failed"
    assert owner.get(f"{API}/sites/{site_id}").status_code == 200


def test_certificate_is_replaced_only_with_matching_key(system_admin):
    path = f"{ADMIN}/certificate"
    certificate, key = (item.decode() for item in certificates.generate_self_signed("localhost"))
    other_key = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    wrong = {"certificate_pem": certificate, "private_key_pem": other_key.decode()}
    assert system_admin.put(path, json=wrong).json()["error"]["code"] == "invalid_certificate"
    data = {"certificate_pem": certificate, "private_key_pem": key}
    assert system_admin.put(path, json=data).status_code == 200
    info = system_admin.get(path).json()
    assert info["subject"] == "CN=localhost" and info["days_left"] == 89
    in_two_months = datetime.now(UTC) + timedelta(days=61)
    assert certificates.read_current(in_two_months).needs_renewal


def test_status_counts_devices(client, system_admin, device_headers):
    send_records(client, device_headers, now() - timedelta(hours=1), 2)
    status = system_admin.get(f"{ADMIN}/status").json()
    assert (status["devices"], status["devices_online"]) == (1, 1)
    assert status["measurements_last_day"] == 2


@pytest.mark.parametrize("data_format", ["csv", "json"])
def test_measurements_are_exported(client, owner, source_id, device_headers, data_format):
    send_records(client, device_headers, now() - timedelta(hours=1), 3)
    path = f"{API}/sources/{source_id}/measurements/export"
    response = owner.get(path, params={"format": data_format})
    if data_format == "json":
        assert len(response.json()) == 3
    else:
        assert len(response.text.splitlines()) == 4


def test_personal_data_can_be_exported_and_deleted(client, owner, site_id, make_user):
    second = make_user("second")
    shared = owner.post(f"{API}/sites", json={"name": "Спільний"}).json()["id"]
    member = {"email": "second@example.com", "role": "owner"}
    owner.put(f"{API}/sites/{shared}/members", json=member)
    data = owner.get(f"{API}/users/me/export").json()
    assert data["profile"]["email"] == "owner@example.com"
    assert "password" not in json.dumps(data)
    assert {site["id"] for site in data["sites"]} == {site_id, shared}

    path = f"{API}/users/me/deletion"
    assert owner.post(path, json={"password": "wrong"}).status_code == 401
    assert owner.post(path, json={"password": PASSWORD}).status_code == 204
    assert owner.get(f"{API}/users/me").status_code == 401
    assert [site["id"] for site in second.get(f"{API}/sites").json()["items"]] == [shared]
    with Session(get_engine()) as db:
        assert db.connection().exec_driver_sql("SELECT count(*) FROM sites").scalar() == 1
