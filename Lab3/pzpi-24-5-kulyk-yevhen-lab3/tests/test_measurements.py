"""Тести пристроїв, приймання вимірювань і агрегатів."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from tests.conftest import API

START = datetime(2026, 12, 20, 10, 59, 40, tzinfo=UTC)
BATCH_PATH = f"{API}/measurements/batch"


def make_batch(count=4, first=0, **changes):
    records = [
        {
            "sequence_no": number,
            "measured_at": (START + timedelta(seconds=10 * number)).isoformat(),
            "duration_s": 10,
            "avg_voltage_v": 5.0,
            "avg_current_a": 2.0,
            "avg_power_w": 10.0,
            "temperature_c": 25.0,
            **changes,
        }
        for number in range(first, first + count)
    ]
    return {"boot_id": str(uuid4()), "records": records}


def get_aggregates(owner, source_id, period):
    path = f"{API}/sources/{source_id}/aggregates"
    return owner.get(path, params={"period": period}).json()["items"]


def test_repeated_batch_does_not_create_duplicates(
    client, owner, source_id, device, device_headers
):
    batch = make_batch()
    first = client.post(BATCH_PATH, json=batch, headers=device_headers)
    second = client.post(BATCH_PATH, json=batch, headers=device_headers)
    assert first.json() == {"received": 4, "inserted": 4, "duplicates": 0}
    assert second.json() == {"received": 4, "inserted": 0, "duplicates": 4}
    assert owner.get(f"{API}/sources/{source_id}/measurements").json()["total"] == 4
    assert owner.get(f"{API}/devices/{device['id']}").json()["last_seen_at"] is not None


def test_aggregates_split_records_by_hour(client, owner, source_id, device_headers):
    client.post(BATCH_PATH, json=make_batch(), headers=device_headers)
    hours = get_aggregates(owner, source_id, "hour")
    assert [item["bucket_start"] for item in hours] == [
        "2026-12-20T10:00:00Z",
        "2026-12-20T11:00:00Z",
    ]
    assert [item["record_count"] for item in hours] == [2, 2]
    day = get_aggregates(owner, source_id, "day")[0]
    # 10 Вт упродовж 40 с становлять 400 Вт·с, тобто 400 / 3600 Вт·год.
    assert day["energy_wh"] == pytest.approx(400 / 3600)
    assert day["avg_power_w"] == pytest.approx(10)


def test_implausible_record_is_marked_and_not_aggregated(client, owner, source_id, device_headers):
    client.post(BATCH_PATH, json=make_batch(), headers=device_headers)
    client.post(
        BATCH_PATH,
        json=make_batch(count=1, first=4, avg_voltage_v=230),
        headers=device_headers,
    )
    items = owner.get(f"{API}/sources/{source_id}/measurements").json()["items"]
    assert [item["is_valid"] for item in items] == [True] * 4 + [False]
    assert get_aggregates(owner, source_id, "day")[0]["record_count"] == 4


def test_concurrent_batches_keep_aggregates_consistent(client, owner, source_id, device_headers):
    batches = [make_batch(count=5, first=10 * index) for index in range(8)]

    def send(batch):
        return client.post(BATCH_PATH, json=batch, headers=device_headers).status_code

    with ThreadPoolExecutor(max_workers=8) as executor:
        assert set(executor.map(send, batches)) == {200}
    assert get_aggregates(owner, source_id, "day")[0]["record_count"] == 40


def test_measurements_are_filtered_by_period(client, owner, source_id, device_headers):
    client.post(BATCH_PATH, json=make_batch(), headers=device_headers)
    params = {"from": "2026-12-20T11:00:00Z", "to": "2026-12-20T11:00:10Z"}
    page = owner.get(f"{API}/sources/{source_id}/measurements", params=params).json()
    assert [item["sequence_no"] for item in page["items"]] == [2]


def test_time_without_zone_is_rejected(client, device_headers):
    batch = make_batch(count=1, measured_at="2026-12-20T10:00:00")
    assert client.post(BATCH_PATH, json=batch, headers=device_headers).status_code == 422


def test_revoked_device_cannot_send_data(client, owner, source_id, device, device_headers):
    wrong_key = {**device_headers, "X-Device-Key": "wrong"}
    assert client.post(BATCH_PATH, json=make_batch(), headers=wrong_key).status_code == 401
    second = {"serial_number": "RW-0002", "name": "Заміна"}
    path = f"{API}/sources/{source_id}/devices"
    assert owner.post(path, json=second).json()["error"]["code"] == "device_already_assigned"

    assert owner.post(f"{API}/devices/{device['id']}/revoke").status_code == 200
    assert client.post(BATCH_PATH, json=make_batch(), headers=device_headers).status_code == 401
    assert owner.post(path, json=second).status_code == 201


def test_device_key_is_shown_once(owner, device):
    assert device["device_key"]
    assert "key" not in owner.get(f"{API}/devices/{device['id']}").text


def test_calibration_is_saved(owner, device):
    path = f"{API}/devices/{device['id']}/calibrations"
    data = {"performed_at": "2026-12-20T09:00:00+02:00", "voltage_gain": 1.01}
    assert owner.post(path, json=data).status_code == 201
    saved = owner.get(path).json()[0]
    assert saved["voltage_gain"] == 1.01
    assert datetime.fromisoformat(saved["performed_at"]) == datetime(2026, 12, 20, 7, tzinfo=UTC)
