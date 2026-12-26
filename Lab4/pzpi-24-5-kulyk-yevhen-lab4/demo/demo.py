"""Під'єднання симулятора до сервера з лабораторної роботи № 3 і перегляд результатів.

Потребує лише стандартної бібліотеки Python і Docker. Дані для входу бере з файла
state.json, який створює програма demo.py серверної частини.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import (
    HTTPDigestAuthHandler,
    HTTPPasswordMgrWithDefaultRealm,
    Request,
    build_opener,
    urlopen,
)

API = "http://127.0.0.1:8000/api/v1"
DEVICE = "http://localhost:8180"
# Під цим іменем симулятор Wokwi бачить комп'ютер, на якому працює.
DEVICE_API = "https://host.wokwi.internal:8443/api/v1"
CERTIFICATE_PATH = Path(__file__).with_name("server.crt")
CERTIFICATE_COMMAND = [
    *("docker", "run", "--rm", "alpine/openssl", "req", "-x509", "-newkey", "ec"),
    *("-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "90"),
    *("-subj", "/CN=host.wokwi.internal"),
    *("-addext", "subjectAltName=DNS:host.wokwi.internal,DNS:localhost"),
    *("-keyout", "-", "-out", "-"),
]


def request(opener, method, url, body=None, headers=None):
    """Надсилає запит і повертає розібрану відповідь."""
    headers = {"Content-Type": "application/json", **(headers or {})}
    data = json.dumps(body).encode() if body is not None else None
    try:
        with opener(Request(url, data, headers, method=method), timeout=30) as response:
            return json.loads(response.read())
    except HTTPError as error:
        raise SystemExit(f"{method} {url}: {error.code} {error.read().decode()}") from error


def read_state(arguments):
    if not arguments.state:
        raise SystemExit("Задайте шлях до state.json параметром --state або змінною RW_STATE")
    return json.loads(Path(arguments.state).read_text(encoding="utf-8"))


def log_in(state, name):
    credentials = {"email": f"{name}@{state['domain']}", "password": state["password"]}
    token = request(urlopen, "POST", f"{API}/auth/login", credentials)["access_token"]
    return {"Authorization": f"Bearer {token}"}


def replace_certificate(arguments):
    """Встановлює на сервер сертифікат з іменем, за яким до нього звертається симулятор."""
    output = subprocess.run(CERTIFICATE_COMMAND, check=True, capture_output=True, text=True).stdout
    key, certificate = (
        re.search(rf"-----BEGIN {kind}-----.+?-----END {kind}-----\n", output, re.DOTALL).group()
        for kind in ("PRIVATE KEY", "CERTIFICATE")
    )
    admin = log_in(read_state(arguments), "system")
    body = {"certificate_pem": certificate, "private_key_pem": key}
    request(urlopen, "PUT", f"{API}/admin/certificate", body, admin)
    CERTIFICATE_PATH.write_text(certificate, encoding="ascii")
    print("Сертифікат замінено")


def open_device(pin):
    """Створює засіб для запитів до вебсторінки пристрою."""
    passwords = HTTPPasswordMgrWithDefaultRealm()
    passwords.add_password(None, DEVICE, "admin", pin)
    return build_opener(HTTPDigestAuthHandler(passwords)).open


def connect(arguments):
    """Передає пристрою адресу сервера, код прив'язки та сертифікат."""
    state = read_state(arguments)
    settings = {
        "server_url": DEVICE_API,
        "serial_number": state["serial"],
        "device_key": state["device_key"],
        "certificate_pem": CERTIFICATE_PATH.read_text(encoding="ascii"),
    }
    request(open_device(arguments.pin), "PUT", f"{DEVICE}/api/settings", settings)
    print("Пристрій прив'язано до сервера")


def local_time(text):
    return datetime.fromisoformat(text).astimezone().strftime("%H:%M:%S")


def show(arguments):
    """Показує останні записи, відключення та події на сервері."""
    state = read_state(arguments)
    owner = log_in(state, "owner")
    source = f"{API}/sources/{state['source_id']}/measurements"
    total = request(urlopen, "GET", f"{source}?limit=1", headers=owner)["total"]
    offset = max(0, total - arguments.count)
    page = request(urlopen, "GET", f"{source}?limit={arguments.count}&offset={offset}", headers=owner)
    print(f"Записів на сервері: {total}\n")
    print("  №  Початок   Тривалість  Напруга  Струм    Потужність  Темп.    Мережа    Час")
    for item in page["items"]:
        temperature = item["temperature_c"]
        print(
            f"{item['sequence_no']:3}  {local_time(item['measured_at'])}  "
            f"{item['duration_s']:6.1f} с    {item['avg_voltage_v']:5.2f} В  "
            f"{item['avg_current_a']:5.3f} А  {item['avg_power_w']:6.2f} Вт   "
            f"{'немає ' if temperature is None else f'{temperature:4.1f}°'}   "
            f"{'є       ' if item['is_mains_present'] else 'відсутня'}  "
            f"{'наближений' if item['is_time_approximate'] else 'точний'}"
        )
    outages = request(urlopen, "GET", f"{API}/sites/{state['site_id']}/outages", headers=owner)
    print("\nОстанні відключення:")
    for outage in outages["items"][:3]:
        end = local_time(outage["ended_at"]) if outage["ended_at"] else "триває"
        print(f"  {local_time(outage['started_at'])} – {end}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", default=os.environ.get("RW_STATE"), help="шлях до state.json")
    commands = parser.add_subparsers(dest="command", required=True)
    certificate = commands.add_parser("certificate", help="замінити сертифікат сервера")
    certificate.set_defaults(run=replace_certificate)
    connection = commands.add_parser("connect", help="прив'язати пристрій до сервера")
    connection.add_argument("pin", help="PIN-код із монітора порту")
    connection.set_defaults(run=connect)
    results = commands.add_parser("show", help="показати дані на сервері")
    results.add_argument("--count", type=int, default=8, help="кількість записів")
    results.set_defaults(run=show)
    arguments = parser.parse_args()
    arguments.run(arguments)


if __name__ == "__main__":
    main()
