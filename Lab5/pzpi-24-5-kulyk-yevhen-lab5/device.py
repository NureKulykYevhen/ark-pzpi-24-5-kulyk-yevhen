"""Під'єднує IoT-клієнт до розгорнутої системи та показує отримані від нього дані."""

import argparse
import json
from datetime import datetime
from urllib.error import HTTPError
from urllib.request import (
    HTTPDigestAuthHandler,
    HTTPPasswordMgrWithDefaultRealm,
    Request,
    build_opener,
)

from client import (
    API_PREFIX,
    CERTIFICATE_PATH,
    Api,
    ApiError,
    log_in,
    read_settings,
    read_state,
    register_device,
    use_utf8,
)

DEVICE_URL = "http://localhost:8180"


def log_in_owner(state: dict) -> Api:
    return log_in(f"owner@{state['domain']}", state["password"])


class DevicePage:
    """Вебсервер пристрою, доступ до якого захищено PIN-кодом."""

    def __init__(self, pin: str) -> None:
        passwords = HTTPPasswordMgrWithDefaultRealm()
        passwords.add_password(None, DEVICE_URL, "admin", pin)
        self.opener = build_opener(HTTPDigestAuthHandler(passwords))

    def call(self, method: str, path: str, body: dict | None = None) -> None:
        data = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json"}
        request = Request(DEVICE_URL + path, data, headers, method=method)
        try:
            self.opener.open(request, timeout=30).close()
        except HTTPError as error:
            reason = "неправильний PIN-код" if error.code == 401 else f"код {error.code}"
            raise SystemExit(f"Пристрій відхилив запит: {reason}") from error
        except OSError as error:
            raise SystemExit(f"Пристрій недоступний: {error}") from error


def connect(arguments: argparse.Namespace) -> None:
    """Реєструє пристрій на сервері та передає йому адресу, ключ і сертифікат."""
    page = DevicePage(arguments.pin)
    page.call("GET", "/api/status")
    state, server = read_state(), read_settings()
    owner = log_in_owner(state)
    source_id = state["iot_source_id"]
    for device in owner.get(f"/sources/{source_id}/devices"):
        if device["revoked_at"] is None:
            owner.post(f"/devices/{device['id']}/revoke")
            print(f"Доступ пристрою {device['serial_number']} відкликано")
    device = register_device(owner, source_id, "IoT-клієнт ESP32")
    page.call(
        "PUT",
        "/api/settings",
        {
            "server_url": f"https://{server['CERTIFICATE_HOST']}:{server['HTTPS_PORT']}{API_PREFIX}",
            "serial_number": device["serial_number"],
            "device_key": device["device_key"],
            "certificate_pem": CERTIFICATE_PATH.read_text(encoding="ascii"),
        },
    )
    print(f"Пристрій {device['serial_number']} під'єднано до сервера")


def restart(arguments: argparse.Namespace) -> None:
    """Перезапускає пристрій; налаштування та буфер записів зберігаються."""
    DevicePage(arguments.pin).call("POST", "/api/restart")
    print("Пристрій перезапускається")


def to_local_time(text: str) -> str:
    return datetime.fromisoformat(text).astimezone().strftime("%H:%M:%S")


def show(arguments: argparse.Namespace) -> None:
    """Показує останні записи IoT-клієнта, відключення та прогноз."""
    state = read_state()
    owner = log_in_owner(state)
    source_path = f"/sources/{state['iot_source_id']}"
    path = f"{source_path}/measurements?limit={arguments.count}"
    total = owner.get(path)["total"]
    records = owner.get(f"{path}&offset={max(0, total - arguments.count)}")["items"]
    print(f"Записів на сервері: {total}")
    for record in records:
        mains = "мережа є" if record["is_mains_present"] else "мережі немає"
        print(
            f"  {to_local_time(record['measured_at'])}  {record['duration_s']:5.1f} с  "
            f"{record['avg_voltage_v']:5.2f} В  {record['avg_current_a']:5.3f} А  "
            f"{record['avg_power_w']:5.2f} Вт  {mains}"
        )
    sessions = owner.get(f"{source_path}/sessions?limit=1")["items"]
    if not sessions:
        print("Відключень не було")
        return
    session = sessions[0]
    summary = owner.get(f"/sessions/{session['id']}/summary")
    end = to_local_time(session["ended_at"]) if session["ended_at"] else "триває"
    print(f"Останнє відключення: {to_local_time(session['started_at'])} – {end}")
    print(f"  віддано {summary['energy_wh']:.3f} Вт·год, повнота {summary['completeness']:.0%}")
    if session["ended_at"] is None:
        show_forecast(owner, source_path)


def show_forecast(owner: Api, source_path: str) -> None:
    try:
        forecast = owner.post(f"{source_path}/forecasts", {})
    except ApiError as error:
        raise SystemExit(f"Прогноз не обчислено: {error}") from error
    kind = "попередній прогноз" if forecast["is_preliminary"] else "прогноз"
    print(
        f"  {kind}: {forecast['predicted_minutes']:.0f} хв, інтервал "
        f"{forecast['lower_minutes']:.0f}–{forecast['upper_minutes']:.0f} хв"
    )


def main() -> None:
    use_utf8()
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    connection = commands.add_parser("connect", help="під'єднати пристрій до сервера")
    connection.add_argument("pin", help="PIN-код із монітора порту")
    connection.set_defaults(run=connect)
    reboot = commands.add_parser("restart", help="перезапустити пристрій")
    reboot.add_argument("pin", help="PIN-код із монітора порту")
    reboot.set_defaults(run=restart)
    results = commands.add_parser("show", help="показати дані на сервері")
    results.add_argument("--count", type=int, default=5, help="кількість записів")
    results.set_defaults(run=show)
    arguments = parser.parse_args()
    arguments.run(arguments)


if __name__ == "__main__":
    main()
