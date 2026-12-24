"""Дані та запити, спільні для тестів бізнес-логіки."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from tests.conftest import API

INTERVAL_S = 600


def now():
    return datetime.now(UTC)


def send_records(client, headers, start, count, **changes):
    """Надсилає записи по 10 хв, які йдуть один за одним."""
    records = [
        {
            "sequence_no": number,
            "measured_at": (start + timedelta(seconds=INTERVAL_S * number)).isoformat(),
            "duration_s": INTERVAL_S,
            "avg_voltage_v": 5.0,
            "avg_current_a": 2.0,
            "avg_power_w": 10.0,
            "temperature_c": 25.0,
            **changes,
        }
        for number in range(count)
    ]
    batch = {"boot_id": str(uuid4()), "records": records}
    response = client.post(f"{API}/measurements/batch", json=batch, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def add_session(owner, source_id, start, **changes):
    data = {"kind": "other", "started_at": start.isoformat(), **changes}
    response = owner.post(f"{API}/sources/{source_id}/sessions", json=data)
    assert response.status_code == 201, response.text
    return response.json()


def run_control_test(client, owner, source_id, headers, start, count=18, **changes):
    """Проводить повний контрольний тест: 18 записів по 10 Вт – це 30 Вт·год."""
    send_records(client, headers, start, count, **changes)
    end = start + timedelta(seconds=INTERVAL_S * count)
    return add_session(
        owner,
        source_id,
        start,
        kind="control_test",
        ended_at=end.isoformat(),
        is_fully_charged=True,
        is_full_discharge=True,
    )


def event_types(owner, site_id):
    items = owner.get(f"{API}/sites/{site_id}/events").json()["items"]
    return [item["type"] for item in items]
