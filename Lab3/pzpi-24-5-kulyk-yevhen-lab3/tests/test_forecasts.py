"""Тести енергії сеансів, контрольних тестів, прогнозів і пояснень."""

from datetime import timedelta

import httpx
import pytest

from app import llm
from app.config import get_settings
from tests.conftest import API
from tests.helpers import add_session, event_types, now, run_control_test, send_records


@pytest.fixture
def three_tests(client, owner, source_id, device_headers):
    """Три сумірні тести з енергією 30 Вт·год кожний."""
    start = now() - timedelta(days=10)
    for day in range(3):
        run_control_test(client, owner, source_id, device_headers, start + timedelta(days=day))


def forecast(user, source_id, **data):
    return user.post(f"{API}/sources/{source_id}/forecasts", json=data)


def get_condition(owner, source_id):
    return owner.get(f"{API}/sources/{source_id}/condition").json()


def test_session_summary_ignores_invalid_records_and_shows_gaps(
    client, owner, source_id, device_headers
):
    start = now() - timedelta(hours=3)
    send_records(client, device_headers, start, 6)
    send_records(client, device_headers, start + timedelta(hours=1), 1, avg_voltage_v=230)
    end = start + timedelta(hours=2)
    session = add_session(owner, source_id, start, ended_at=end.isoformat())
    summary = owner.get(f"{API}/sessions/{session['id']}/summary").json()
    assert summary["energy_wh"] == pytest.approx(10)
    assert summary["completeness"] == pytest.approx(0.5)
    assert summary["average_power_w"] == pytest.approx(10)
    assert summary["invalid_records"] == 1


def test_forecast_without_tests_is_preliminary(owner, source_id):
    result = forecast(owner, source_id, power_w=10, is_fully_charged=True).json()
    assert result["predicted_minutes"] == pytest.approx(360)
    assert result["is_preliminary"] and result["is_reliable"]
    assert result["warnings"] == ["too_few_tests"]
    # Невизначеність √(0,20² + 0,05²).
    assert result["relative_uncertainty"] == pytest.approx(0.2062, abs=1e-4)


def test_forecast_uses_median_of_comparable_tests(
    client, owner, source_id, device_headers, three_tests
):
    start = now() - timedelta(days=5)
    run_control_test(client, owner, source_id, device_headers, start, count=9, avg_power_w=20)
    run_control_test(
        client, owner, source_id, device_headers, start + timedelta(days=1), temperature_c=27
    )
    result = forecast(owner, source_id, power_w=5, is_fully_charged=True).json()
    assert result["reference_energy_wh"] == pytest.approx(30)
    assert result["reference_test_count"] == 4
    assert result["predicted_minutes"] == pytest.approx(360)
    assert not result["is_preliminary"]


def test_active_session_reduces_remaining_energy(
    client, owner, source_id, device_headers, three_tests
):
    start = now() - timedelta(hours=1)
    add_session(owner, source_id, start, is_fully_charged=True)
    send_records(client, device_headers, start, 6)
    result = forecast(owner, source_id).json()
    # Потужність 10 Вт виміряно, тому з 30 Вт·год лишилося 20 Вт·год.
    assert result["average_power_w"] == pytest.approx(10)
    assert result["delivered_energy_wh"] == pytest.approx(10)
    assert result["predicted_minutes"] == pytest.approx(120)
    assert result["is_reliable"]


def test_gaps_and_unconfirmed_charge_make_forecast_unreliable(
    client, owner, source_id, device_headers
):
    start = now() - timedelta(hours=2)
    add_session(owner, source_id, start)
    send_records(client, device_headers, start, 6)
    result = forecast(owner, source_id, power_w=5).json()
    assert not result["is_reliable"]
    assert set(result["warnings"]) == {"charge_not_confirmed", "data_gaps", "too_few_tests"}


def test_forecast_follows_load_profile(owner, site_id, source_id):
    path = f"{API}/sites/{site_id}"
    lamp = owner.post(f"{path}/appliances", json={"name": "Лампа", "power_w": 30}).json()["id"]
    router = owner.post(f"{path}/appliances", json={"name": "Wi-Fi", "power_w": 10}).json()["id"]
    items = [
        {"appliance_id": router, "duration_minutes": 120},
        {"appliance_id": lamp, "start_minute": 60, "duration_minutes": 60},
    ]
    profile = owner.post(f"{path}/load-profiles", json={"name": "Вечір", "items": items}).json()
    result = forecast(owner, source_id, load_profile_id=profile["id"]).json()
    # Цикл віддає 50 Вт·год за 120 хв, решту 10 Вт·год – наступна година.
    assert result["predicted_minutes"] == pytest.approx(180)


def test_forecast_requires_known_load(owner, source_id):
    assert forecast(owner, source_id).json()["error"]["code"] == "load_required"
    unknown = forecast(owner, source_id, load_profile_id=999)
    assert unknown.json()["error"]["code"] == "invalid_reference"
    assert forecast(owner, source_id, load_profile_id=1, power_w=5).status_code == 422


def test_viewer_can_forecast_but_stranger_cannot(owner, make_user, site_id, source_id):
    viewer, stranger = make_user("viewer"), make_user("stranger")
    member = {"email": "viewer@example.com", "role": "viewer"}
    owner.put(f"{API}/sites/{site_id}/members", json=member)
    assert forecast(viewer, source_id, power_w=5).status_code == 201
    assert forecast(stranger, source_id, power_w=5).status_code == 404


def test_forecast_is_compared_with_actual_runtime(owner, source_id):
    start = now()
    session = add_session(owner, source_id, start, is_fully_charged=True)
    created = forecast(owner, source_id, power_w=10).json()
    path = f"{API}/sessions/{session['id']}"
    end = (start + timedelta(minutes=300)).isoformat()

    owner.patch(path, json={"ended_at": end})
    saved = owner.get(f"{API}/forecasts/{created['id']}").json()
    assert saved["relative_error"] is None

    owner.patch(path, json={"is_full_discharge": True})
    saved = owner.get(f"{API}/forecasts/{created['id']}").json()
    assert saved["actual_minutes"] == pytest.approx(300, abs=0.2)
    assert saved["relative_error"] == pytest.approx(0.2, abs=0.01)


def test_degraded_test_creates_event(
    client, owner, site_id, source_id, device_headers, three_tests
):
    assert get_condition(owner, source_id)["change"] == pytest.approx(0)
    assert "test_degradation" not in event_types(owner, site_id)
    start = now() - timedelta(days=2)
    run_control_test(client, owner, source_id, device_headers, start, count=12)
    condition = get_condition(owner, source_id)
    assert condition["change"] == pytest.approx(-1 / 3)
    assert condition["lower_change"] < condition["change"] < condition["upper_change"] < 0
    assert len(condition["tests"]) == 4
    assert event_types(owner, site_id).count("test_degradation") == 1


def explain(owner, source_id):
    created = forecast(owner, source_id, power_w=10, is_fully_charged=True).json()
    return owner.post(f"{API}/forecasts/{created['id']}/explanation").json()


def test_explanation_uses_template_without_llm(owner, source_id):
    result = explain(owner, source_id)
    assert result["explanation_source"] == "template"
    assert "360 хв" in result["explanation"]
    assert "[calibration:none]" in result["explanation"]
    assert "а не точне вимірювання" in result["explanation"]


@pytest.fixture
def llm_answer(monkeypatch):
    """Замінює зовнішній сервіс і запам'ятовує надісланий запит."""
    settings = get_settings()
    for name in ("llm_api_url", "llm_api_key", "llm_model"):
        monkeypatch.setattr(settings, name, "https://llm.test/chat")
    state = {}

    def post(url, json, **_options):
        state["prompt"] = json["messages"][1]["content"]
        answer = state["answer"]
        content = answer(state["prompt"]) if callable(answer) else answer
        body = {"choices": [{"message": {"content": content}}]}
        return httpx.Response(200, json=body, request=httpx.Request("POST", url))

    monkeypatch.setattr(llm.httpx, "post", post)
    return state


def test_grounded_llm_answer_is_accepted_without_personal_data(owner, source_id, llm_answer):
    llm_answer["answer"] = lambda prompt: "Коротко: " + prompt.replace("\n", " ")
    result = explain(owner, source_id)
    assert result["explanation_source"] == "llm"
    assert result["explanation"].startswith("Коротко")
    for private in ("owner", "example.com", "Оселя", "Павербанк"):
        assert private not in llm_answer["prompt"]


@pytest.mark.parametrize(
    "answer",
    [
        lambda prompt: prompt + " Заряд становить 87 %.",
        lambda prompt: prompt.replace("[load:w]", ""),
        lambda prompt: prompt + " [forecast:999]",
        "",
    ],
    ids=["unknown-number", "missing-reference", "unknown-reference", "empty"],
)
def test_ungrounded_llm_answer_is_replaced(owner, source_id, llm_answer, answer):
    llm_answer["answer"] = answer
    assert explain(owner, source_id)["explanation_source"] == "template"
