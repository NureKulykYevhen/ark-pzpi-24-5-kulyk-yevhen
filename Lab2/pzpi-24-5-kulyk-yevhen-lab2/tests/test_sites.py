"""Тести об'єктів, доступу, джерел і профілів навантаження."""

from tests.conftest import API


def share(owner, site_id, name, role):
    data = {"email": f"{name}@example.com", "role": role}
    return owner.put(f"{API}/sites/{site_id}/members", json=data)


def test_stranger_cannot_discover_site(make_user, site_id, source_id, device):
    stranger = make_user("stranger")
    for path in (f"sites/{site_id}", f"sources/{source_id}", f"devices/{device['id']}"):
        assert stranger.get(f"{API}/{path}").status_code == 404
    assert stranger.get(f"{API}/sites").json()["total"] == 0


def test_viewer_reads_but_does_not_change(owner, make_user, site_id, source_id):
    viewer = make_user("viewer")
    assert share(owner, site_id, "viewer", "viewer").status_code == 200
    assert viewer.get(f"{API}/sources/{source_id}").status_code == 200
    response = viewer.patch(f"{API}/sources/{source_id}", json={"name": "Інша назва"})
    assert response.status_code == 403


def test_revoked_member_loses_access(owner, make_user, site_id):
    viewer = make_user("viewer")
    member = share(owner, site_id, "viewer", "viewer").json()
    path = f"{API}/sites/{site_id}/members/{member['user_id']}"
    assert owner.delete(path).status_code == 204
    assert viewer.get(f"{API}/sites/{site_id}").status_code == 404


def test_site_keeps_at_least_one_owner(owner, site_id):
    user_id = owner.get(f"{API}/users/me").json()["id"]
    assert share(owner, site_id, "owner", "viewer").status_code == 409
    response = owner.delete(f"{API}/sites/{site_id}/members/{user_id}")
    assert response.json()["error"]["code"] == "last_owner"


def test_names_follow_ukrainian_alphabet(owner):
    for name in ("Їдальня", "Ґанок", "Яхта", "Гараж", "Івушка", "Дача"):
        owner.post(f"{API}/sites", json={"name": name})
    names = [site["name"] for site in owner.get(f"{API}/sites").json()["items"]]
    assert names == ["Гараж", "Ґанок", "Дача", "Івушка", "Їдальня", "Яхта"]


def test_pagination_reports_total(owner):
    for index in range(3):
        owner.post(f"{API}/sites", json={"name": f"Об'єкт {index}"})
    page = owner.get(f"{API}/sites", params={"limit": 2, "offset": 2}).json()
    assert (len(page["items"]), page["total"]) == (1, 3)


def test_source_rejects_non_positive_energy(owner, site_id):
    data = {"name": "X", "nominal_energy_wh": 0, "usable_energy_wh": 1, "output_voltage_v": 5}
    response = owner.post(f"{API}/sites/{site_id}/sources", json=data)
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "body.nominal_energy_wh"


def test_profile_protects_used_appliance(owner, site_id):
    appliance = owner.post(
        f"{API}/sites/{site_id}/appliances", json={"name": "Маршрутизатор", "power_w": 8}
    ).json()
    items = [{"appliance_id": appliance["id"], "duration_minutes": 240}]
    profile = owner.post(
        f"{API}/sites/{site_id}/load-profiles", json={"name": "Вечір", "items": items}
    )
    assert profile.status_code == 201
    response = owner.delete(f"{API}/appliances/{appliance['id']}")
    assert response.json()["error"]["code"] == "resource_in_use"

    items[0]["quantity"] = 2
    path = f"{API}/load-profiles/{profile.json()['id']}"
    updated = owner.patch(path, json={"items": items}).json()
    assert [item["quantity"] for item in updated["items"]] == [2]
    assert updated["name"] == "Вечір"


def test_profile_rejects_appliance_of_other_site(owner, site_id):
    other_site = owner.post(f"{API}/sites", json={"name": "Офіс"}).json()["id"]
    appliance = owner.post(
        f"{API}/sites/{other_site}/appliances", json={"name": "Лампа", "power_w": 5}
    ).json()
    items = [{"appliance_id": appliance["id"], "duration_minutes": 60}]
    response = owner.post(
        f"{API}/sites/{site_id}/load-profiles", json={"name": "Вечір", "items": items}
    )
    assert response.json()["error"]["code"] == "invalid_reference"
