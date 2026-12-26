"""Перевіряє стабільність, відновлення після збоїв і захист розгорнутої системи.

Під час перевірки сервіси перезапускаються, тому інші програми не повинні
користуватися системою. Перед нею потрібно виконати check_features.py.
"""

import http.client
import json
import socket
import ssl
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from statistics import median, quantiles

from check_features import Report, error_status
from client import (
    ROOT,
    Api,
    ApiError,
    Device,
    compose,
    log_in,
    read_settings,
    read_state,
    register_device,
    use_utf8,
)

CLIENTS = 20
LOAD_SECONDS = 15
RECORD_S = 1
SETTLE_S = 3
RECOVERY_LIMIT_S = 90
LOGIN_ATTEMPTS = 60
STOP_API = ("python", "-c", "import os, signal; os.kill(1, signal.SIGTERM)")
CRASH_DB = ("su", "postgres", "-c", "pg_ctl stop -m immediate")
# Після збою з'єднання або код 5xx: запис лишається в черзі, спроба повторюється.
SEND_ERRORS = (OSError, http.client.HTTPException, ApiError)


class BufferedSender(threading.Thread):
    """Передає записи так само, як IoT-клієнт: зберігає їх, доки сервер не підтвердить."""

    def __init__(self, device: Device) -> None:
        super().__init__(daemon=True)
        self.device = device
        self.created = 0
        self.max_queue = 0
        self.repeated = 0
        self._queue: list[dict] = []
        self._finished = threading.Event()

    def run(self) -> None:
        while not self._finished.is_set() or self._queue:
            if not self._finished.is_set():
                start = datetime.now(UTC) - timedelta(seconds=RECORD_S)
                self._queue += self.device.build(start, 1, duration_s=RECORD_S)
                self.created += 1
            self.max_queue = max(self.max_queue, len(self._queue))
            self._send()
            time.sleep(RECORD_S)

    def _send(self) -> None:
        try:
            result = self.device.send(self._queue)
        except SEND_ERRORS:
            return
        self.repeated += result["duplicates"]
        self._queue.clear()

    def finish(self) -> None:
        self._finished.set()
        self.join(RECOVERY_LIMIT_S)


def is_available() -> bool:
    try:
        Api().request("GET", "/health", prefix="")
    except SEND_ERRORS:
        return False
    return True


def measure_recovery(action) -> float:
    """Виконує дію, що спричиняє збій, і повертає час до першої успішної відповіді."""
    start = time.monotonic()
    action()
    while not is_available():
        if time.monotonic() - start > RECOVERY_LIMIT_S:
            raise SystemExit("Система не відновилася")
        time.sleep(0.5)
    return time.monotonic() - start


def stop_process(service: str, *command: str) -> None:
    """Завершує головний процес контейнера зсередини; код помилки тут очікуваний."""
    arguments = ["docker", "compose", "exec", "-T", service, *command]
    subprocess.run(arguments, cwd=ROOT, capture_output=True)
    time.sleep(1)


def read_start_time(service: str) -> str:
    """Повертає час останнього запуску контейнера сервісу."""
    name = f"reservewatch-lab5-{service}-1"
    command = ["docker", "inspect", "--format", "{{.State.StartedAt}}", name]
    return subprocess.run(command, capture_output=True, encoding="utf-8", check=True).stdout


def check_security(report: Report) -> None:
    report.title("Захист і мережа")
    services = [json.loads(line) for line in compose("ps", "--format", "json").splitlines()]
    published = {
        service["Service"]
        for service in services
        if any(port["PublishedPort"] for port in service["Publishers"] or [])
    }
    report.check("ззовні доступний лише проксі-сервер", published == {"proxy"})

    port = int(read_settings()["HTTPS_PORT"])
    try:
        http.client.HTTPSConnection("localhost", port, timeout=10).request("GET", "/health")
        is_rejected = False
    except ssl.SSLCertVerificationError:
        is_rejected = True
    report.check("клієнт без сертифіката сервера відхиляє з'єднання", is_rejected)

    context = ssl.create_default_context()
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    with socket.create_connection(("localhost", port), 10) as connection:
        with context.wrap_socket(connection) as secured:
            version = secured.version()
    report.check("з'єднання захищене", version in ("TLSv1.2", "TLSv1.3"), version)


def run_client(token_headers: dict[str, str], paths: list[str], finish: float) -> list[float]:
    """Імітує користувача, який безперервно переглядає дані; повертає тривалість запитів."""
    api = Api(token_headers)
    durations = []
    while time.monotonic() < finish:
        start = time.monotonic()
        api.get(paths[len(durations) % len(paths)])
        durations.append(time.monotonic() - start)
    return durations


def check_load(report: Report, owner: Api, state: dict) -> None:
    report.title(f"Навантаження: {CLIENTS} одночасних користувачів, {LOAD_SECONDS} с")
    source_path = f"/sources/{state['source_id']}"
    paths = [
        f"/sites/{state['site_id']}/outages",
        f"{source_path}/condition",
        f"{source_path}/measurements?limit=100",
        f"{source_path}/aggregates?period=hour",
    ]
    finish = time.monotonic() + LOAD_SECONDS
    with ThreadPoolExecutor(CLIENTS) as pool:
        tasks = [pool.submit(run_client, owner.headers, paths, finish) for _ in range(CLIENTS)]
        failed = sum(task.exception() is not None for task in tasks)
        durations = [
            duration for task in tasks if not task.exception() for duration in task.result()
        ]
    p95 = quantiles(durations, n=20)[-1]
    report.check(
        "усі запити виконано без помилок",
        failed == 0,
        f"{len(durations)} запитів, медіана {median(durations) * 1000:.0f} мс, "
        f"95 % – до {p95 * 1000:.0f} мс",
    )


def recreate() -> None:
    """Вилучає контейнери й створює їх знову; дані мають лишитися в томах."""
    compose("down")
    compose("up", "--detach", "--wait")


def check_recovery(report: Report, owner: Api, state: dict) -> None:
    report.title("Збої під час безперервного передавання записів")
    source_id = state["iot_source_id"]
    for item in owner.get(f"/sources/{source_id}/devices"):
        if item["revoked_at"] is None:
            owner.post(f"/devices/{item['id']}/revoke")
    data = register_device(owner, source_id, "Перевірка стабільності")
    path = f"/sources/{source_id}/measurements?limit=1"
    before = owner.get(path)["total"]
    sender = BufferedSender(Device(data["serial_number"], data["device_key"]))
    sender.start()
    failures = [
        ("перезапуск сервера", "api", lambda: compose("restart", "api")),
        ("перезапуск проксі-сервера", "proxy", lambda: compose("restart", "proxy")),
        ("перезапуск бази даних", "db", lambda: compose("restart", "db")),
        ("завершення процесу сервера", "api", lambda: stop_process("api", *STOP_API)),
        ("аварійна зупинка бази даних", "db", lambda: stop_process("db", *CRASH_DB)),
        ("перестворення всіх контейнерів", "api", recreate),
    ]
    for name, service, action in failures:
        time.sleep(SETTLE_S)
        started_at = read_start_time(service)
        seconds = measure_recovery(action)
        is_restarted = read_start_time(service) != started_at
        report.check(name, is_restarted, f"система відповіла через {seconds:.1f} с")
    time.sleep(SETTLE_S)
    sender.finish()
    saved = owner.get(path)["total"] - before
    report.check(
        "жодного запису не втрачено і не продубльовано",
        saved == sender.created,
        f"створено {sender.created}, збережено {saved}, "
        f"найбільша черга {sender.max_queue}, повторів {sender.repeated}",
    )


def check_login_limit(report: Report) -> None:
    report.title("Обмеження спроб входу")
    credentials = {"email": "nobody@example.com", "password": "wrong-password"}
    api = Api()
    statuses = [
        error_status(lambda: api.post("/auth/login", credentials)) for _ in range(LOGIN_ATTEMPTS)
    ]
    report.check(
        "надмірні спроби входу відхилено",
        statuses[0] == 401 and 429 in statuses,
        f"код 401 – {statuses.count(401)}, код 429 – {statuses.count(429)}",
    )


def show_resources(report: Report) -> None:
    report.title("Ресурси контейнерів")
    names = compose("ps", "--format", "{{.Name}}").split()
    template = "  {{.Name}}: пам'ять {{.MemUsage}}, процесор {{.CPUPerc}}"
    command = ["docker", "stats", "--no-stream", "--format", template, *names]
    print(subprocess.run(command, capture_output=True, encoding="utf-8").stdout.rstrip())


def main() -> None:
    use_utf8()
    state = read_state()
    owner = log_in(f"owner@{state['domain']}", state["password"])
    report = Report()
    check_security(report)
    check_load(report, owner, state)
    check_recovery(report, owner, state)
    show_resources(report)
    check_login_limit(report)
    print(f"\nУспішних перевірок: {report.passed}, невдалих: {report.failed}")
    raise SystemExit(report.failed > 0)


if __name__ == "__main__":
    main()
