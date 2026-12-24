"""Емулятор вимірювального пристрою та початкові дані для демонстрації.

Потребує лише стандартної бібліотеки Python і запущеного docker compose.
Дані для входу зберігаються у файлі state.json, який не потрапляє до Git.
"""

import argparse
import json
import secrets
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

API = "http://127.0.0.1:8000/api/v1"
STATE_PATH = Path(__file__).with_name("state.json")
PROJECT_PATH = Path(__file__).resolve().parent.parent
RECORD_S = 60
ADMIN_ROLES = {"data": "data_admin", "system": "system_admin"}


def call(method, path, body=None, headers=None):
    """Надсилає запит до API й повертає розібрану відповідь."""
    headers = {"Content-Type": "application/json", **(headers or {})}
    data = json.dumps(body).encode() if body is not None else None
    request = Request(API + path, data, headers, method=method)
    try:
        with urlopen(request, timeout=30) as response:
            content = response.read()
    except HTTPError as error:
        raise SystemExit(f"{method} {path}: {error.code} {error.read().decode()}") from error
    return json.loads(content) if content else None


def log_in(state, name):
    """Повертає новий маркер доступу користувача."""
    credentials = {"email": f"{name}@{state['domain']}", "password": state["password"]}
    return call("POST", "/auth/login", credentials)["access_token"]


def read_state():
    if not STATE_PATH.exists():
        raise SystemExit("Спершу виконайте: python demo/demo.py prepare")
    return json.loads(STATE_PATH.read_text(encoding="utf-8"))


def send(state, start, count, power_w=10.0, mains=True):
    """Передає щохвилинні записи від імені пристрою."""
    headers = {"X-Device-Serial": state["serial"], "X-Device-Key": state["device_key"]}
    records = [
        {
            "sequence_no": number,
            "measured_at": (start + timedelta(seconds=RECORD_S * number)).isoformat(),
            "duration_s": RECORD_S,
            "avg_voltage_v": 5.0,
            "avg_current_a": power_w / 5,
            "avg_power_w": power_w,
            "temperature_c": 25.0,
            "is_mains_present": mains,
        }
        for number in range(count)
    ]
    batch = {"boot_id": str(uuid4()), "records": records}
    return call("POST", "/measurements/batch", batch, headers)


def run_test(state, owner, start, minutes, power_w):
    """Проводить повний контрольний тест у минулому."""
    send(state, start, minutes, power_w)
    session = {
        "kind": "control_test",
        "started_at": start.isoformat(),
        "ended_at": (start + timedelta(minutes=minutes)).isoformat(),
        "is_fully_charged": True,
        "is_full_discharge": True,
    }
    call("POST", f"/sources/{state['source_id']}/sessions", session, owner)


def prepare(_arguments):
    """Створює користувачів, об'єкт, пристрій і три контрольні тести."""
    suffix = secrets.token_hex(3)
    state = {"domain": f"demo-{suffix}.example.com", "password": secrets.token_urlsafe(12)}
    for name in ("owner", *ADMIN_ROLES):
        email = f"{name}@{state['domain']}"
        account = {"email": email, "password": state["password"], "full_name": f"Demo {name}"}
        call("POST", "/auth/register", account)
        if name in ADMIN_ROLES:
            command = ["docker", "compose", "exec", "-T", "api", "python", "-m", "app.cli"]
            command += ["set-role", email, ADMIN_ROLES[name]]
            subprocess.run(command, check=True, cwd=PROJECT_PATH, stdout=subprocess.DEVNULL)
    owner = {"Authorization": f"Bearer {log_in(state, 'owner')}"}

    site_id = call("POST", "/sites", {"name": "Оселя"}, owner)["id"]
    source = {
        "name": "Павербанк 20 000 мА·год",
        "nominal_energy_wh": 74,
        "usable_energy_wh": 60,
        "output_voltage_v": 5,
    }
    state["site_id"] = site_id
    state["source_id"] = call("POST", f"/sites/{site_id}/sources", source, owner)["id"]
    device = {"serial_number": f"RW-{suffix}", "name": "Вимірювач"}
    device = call("POST", f"/sources/{state['source_id']}/devices", device, owner)
    state |= {"serial": device["serial_number"], "device_key": device["device_key"]}
    now = datetime.now(UTC)
    calibration = {"performed_at": (now - timedelta(days=7)).isoformat()}
    call("POST", f"/devices/{device['id']}/calibrations", calibration, owner)

    items = []
    for name, power_w, start_minute in (("Маршрутизатор", 9, 0), ("Лампа", 5, 30)):
        appliance = {"name": name, "power_w": power_w}
        appliance_id = call("POST", f"/sites/{site_id}/appliances", appliance, owner)["id"]
        items.append(
            {
                "appliance_id": appliance_id,
                "start_minute": start_minute,
                "duration_minutes": 60 - start_minute,
            }
        )
    profile = {"name": "Вечір", "items": items}
    profile = call("POST", f"/sites/{site_id}/load-profiles", profile, owner)
    state["load_profile_id"] = profile["id"]
    for days_ago, power_w in ((5, 10.2), (4, 10.0), (3, 9.9)):
        run_test(state, owner, now - timedelta(days=days_ago), 180, power_w)
    STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
    show_tokens(None)


def show_tokens(_arguments):
    """Друкує ідентифікатори й нові маркери для кнопки Authorize."""
    state = read_state()
    for key in ("site_id", "source_id", "load_profile_id"):
        print(f"{key}: {state[key]}")
    for name in ("owner", *ADMIN_ROLES):
        print(f"\n{name}:\n{log_in(state, name)}")


def power_off(arguments):
    """Передає запис із мережею та записи про роботу без неї до поточної миті."""
    state = read_state()
    start = datetime.now(UTC) - timedelta(minutes=arguments.minutes)
    send(state, start - timedelta(minutes=1), 1)
    print(send(state, start, arguments.minutes, mains=False))


def send_one(arguments):
    """Передає один поточний запис."""
    start = datetime.now(UTC) - timedelta(seconds=1)
    print(send(read_state(), start, 1, mains=arguments.command == "power-on"))


def degrade(_arguments):
    """Проводить тест, у якому джерело віддало на третину менше енергії."""
    state = read_state()
    owner = {"Authorization": f"Bearer {log_in(state, 'owner')}"}
    run_test(state, owner, datetime.now(UTC) - timedelta(days=1), 120, 10.0)
    print("Тест додано")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare", help="створити дані").set_defaults(run=prepare)
    commands.add_parser("tokens", help="показати маркери").set_defaults(run=show_tokens)
    outage = commands.add_parser("power-off", help="почати відключення")
    outage.add_argument("--minutes", type=int, default=100, help="скільки хвилин воно триває")
    outage.set_defaults(run=power_off)
    commands.add_parser("send", help="один запис без мережі").set_defaults(run=send_one)
    commands.add_parser("power-on", help="завершити відключення").set_defaults(run=send_one)
    commands.add_parser("degrade", help="погіршений тест").set_defaults(run=degrade)
    arguments = parser.parse_args()
    arguments.run(arguments)


if __name__ == "__main__":
    main()
