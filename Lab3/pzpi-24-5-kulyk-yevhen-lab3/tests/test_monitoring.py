"""Тести журналу відключень за даними пристрою та подій."""

from datetime import timedelta

from sqlalchemy.orm import Session

from app.database import get_engine
from app.services import monitoring
from tests.conftest import API
from tests.helpers import add_session, event_types, now, send_records


def get_items(owner, path):
    return owner.get(f"{API}/{path}").json()["items"]


def test_mains_loss_starts_and_ends_outage(client, owner, site_id, source_id, device_headers):
    start = now() - timedelta(hours=3)
    send_records(client, device_headers, start, 1, is_mains_present=True)
    lost_at = start + timedelta(minutes=10)
    send_records(client, device_headers, lost_at, 3, is_mains_present=False)
    outage = get_items(owner, f"sites/{site_id}/outages")[0]
    session = get_items(owner, f"sources/{source_id}/sessions")[0]
    assert outage["origin"] == "device" and outage["ended_at"] is None
    assert session["outage_id"] == outage["id"] and session["kind"] == "outage"

    send_records(client, device_headers, start + timedelta(hours=1), 1, is_mains_present=True)
    assert get_items(owner, f"sites/{site_id}/outages")[0]["ended_at"] is not None
    assert get_items(owner, f"sources/{source_id}/sessions")[0]["ended_at"] is not None
    assert event_types(owner, site_id) == ["outage_ended", "outage_started"]


def test_late_records_do_not_reopen_outage(client, owner, site_id, device_headers):
    start = now() - timedelta(hours=3)
    send_records(client, device_headers, start, 1, is_mains_present=True)
    earlier = start - timedelta(hours=1)
    send_records(client, device_headers, earlier, 1, is_mains_present=False)
    approximate = {"is_mains_present": False, "is_time_approximate": True}
    send_records(client, device_headers, start + timedelta(hours=1), 1, **approximate)
    assert get_items(owner, f"sites/{site_id}/outages") == []


def test_control_test_is_not_replaced_by_outage(client, owner, source_id, device_headers):
    start = now() - timedelta(hours=1)
    test = add_session(owner, source_id, start, kind="control_test")
    send_records(client, device_headers, start, 2, is_mains_present=False)
    sessions = get_items(owner, f"sources/{source_id}/sessions")
    assert [item["id"] for item in sessions] == [test["id"]]


def test_low_runtime_event_is_created_once(client, owner, site_id, source_id, device_headers):
    # За 5 год 40 хв віддано 56,7 з 60 Вт·год: за 10 Вт лишилося 20 хв.
    start = now() - timedelta(minutes=340)
    add_session(owner, source_id, start, is_fully_charged=True)
    send_records(client, device_headers, start, 17)
    assert event_types(owner, site_id) == []
    middle = start + timedelta(minutes=170)
    send_records(client, device_headers, middle, 17)
    assert event_types(owner, site_id) == ["low_runtime"]
    send_records(client, device_headers, now() - timedelta(minutes=1), 1)
    assert event_types(owner, site_id) == ["low_runtime"]


def test_offline_device_creates_one_event_per_silence(client, owner, site_id, device_headers):
    send_records(client, device_headers, now() - timedelta(hours=1), 1)
    with Session(get_engine()) as db:
        assert monitoring.find_offline_devices(db, now()) == 0
        later = now() + timedelta(minutes=11)
        assert monitoring.find_offline_devices(db, later) == 1
        assert monitoring.find_offline_devices(db, later + timedelta(minutes=5)) == 0
    assert event_types(owner, site_id) == ["device_offline"]
