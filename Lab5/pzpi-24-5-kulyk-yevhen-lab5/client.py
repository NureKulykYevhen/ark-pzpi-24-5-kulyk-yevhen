"""Спільний код програм розгортання та перевірки: Docker Compose і запити до API."""

import http.client
import json
import secrets
import ssl
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
CERTIFICATE_PATH = ROOT / "server.crt"
STATE_PATH = ROOT / "state.json"
API_PREFIX = "/api/v1"
TIMEOUT_S = 60
# Nginx закриває з'єднання після 75 с без запитів.
MAX_IDLE_S = 60


class ApiError(Exception):
    """Відповідь сервера з кодом помилки."""

    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"{status}: {body}")
        self.status = status


def use_utf8() -> None:
    """Дає змогу виводити українські літери в консолі Windows."""
    sys.stdout.reconfigure(encoding="utf-8")


def compose(*arguments: str) -> str:
    """Виконує команду Docker Compose; у разі помилки показує її причину."""
    command = ["docker", "compose", *arguments]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, encoding="utf-8")
    if result.returncode:
        raise SystemExit(f"{' '.join(command)}\n{result.stderr}")
    return result.stdout


def read_settings() -> dict[str, str]:
    """Зчитує параметри з файла .env."""
    path = ROOT / ".env"
    if not path.exists():
        raise SystemExit("Спершу виконайте: python deploy.py")
    lines = path.read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))


def create_tls_context() -> ssl.SSLContext:
    """Довіряє лише сертифікатові цього сервера.

    Сертифікат видано на ім'я, за яким сервер бачить IoT-клієнт, а програми
    звертаються до localhost. Тому замість імені перевіряється сам сертифікат.
    """
    context = ssl.create_default_context(cafile=CERTIFICATE_PATH)
    context.check_hostname = False
    return context


class Api:
    """Клієнт API з одним постійним з'єднанням і заголовками автентифікації."""

    def __init__(self, headers: dict[str, str] | None = None) -> None:
        self.headers = {"Content-Type": "application/json", **(headers or {})}
        port = int(read_settings()["HTTPS_PORT"])
        self._connection = http.client.HTTPSConnection(
            "localhost", port, timeout=TIMEOUT_S, context=create_tls_context()
        )
        self._used_at = time.monotonic()

    def request(self, method: str, path: str, body=None, prefix: str = API_PREFIX):
        """Надсилає запит і повертає JSON або текст; помилку подає як ApiError."""
        if body is not None and not isinstance(body, str):
            body = json.dumps(body)
        data = None if body is None else body.encode()
        if time.monotonic() - self._used_at > MAX_IDLE_S:
            self._connection.close()
        self._used_at = time.monotonic()
        try:
            self._connection.request(method, prefix + path, data, self.headers)
            response = self._connection.getresponse()
            text = response.read().decode()
        except (OSError, http.client.HTTPException):
            # Після збою наступний запит відкриє нове з'єднання.
            self._connection.close()
            raise
        if response.status >= 400:
            raise ApiError(response.status, text)
        is_json = response.getheader("Content-Type", "").startswith("application/json")
        return json.loads(text) if text and is_json else text

    def get(self, path: str):
        return self.request("GET", path)

    def post(self, path: str, body=None):
        return self.request("POST", path, body)

    def patch(self, path: str, body):
        return self.request("PATCH", path, body)

    def put(self, path: str, body):
        return self.request("PUT", path, body)


def log_in(email: str, password: str) -> Api:
    """Повертає клієнт, автентифікований як користувач."""
    tokens = Api().post("/auth/login", {"email": email, "password": password})
    return Api({"Authorization": f"Bearer {tokens['access_token']}"})


def register(domain: str, password: str, name: str, role: str | None = None) -> str:
    """Створює користувача й, за потреби, призначає йому роль командою на сервері."""
    email = f"{name}@{domain}"
    account = {"email": email, "password": password, "full_name": f"Demo {name}"}
    Api().post("/auth/register", account)
    if role:
        compose("exec", "-T", "api", "python", "-m", "app.cli", "set-role", email, role)
    return email


class Device:
    """Замінник вимірювального пристрою, який передає записи з потрібними значеннями."""

    def __init__(self, serial_number: str, device_key: str) -> None:
        self._api = Api({"X-Device-Serial": serial_number, "X-Device-Key": device_key})
        self._boot_id = str(uuid4())
        self._sequence_no = 0

    def build(
        self,
        start: datetime,
        count: int,
        *,
        duration_s: int = 60,
        power_w: float = 10.0,
        is_mains_present: bool = True,
    ) -> list[dict]:
        """Формує послідовні записи зі сталою потужністю за напруги 5 В."""
        records = []
        for index in range(count):
            measured_at = start + timedelta(seconds=duration_s * index)
            records.append(
                {
                    "sequence_no": self._sequence_no,
                    "measured_at": measured_at.isoformat(),
                    "duration_s": duration_s,
                    "avg_voltage_v": 5.0,
                    "avg_current_a": power_w / 5,
                    "avg_power_w": power_w,
                    "temperature_c": 25.0,
                    "is_mains_present": is_mains_present,
                }
            )
            self._sequence_no += 1
        return records

    def send(self, records: list[dict]) -> dict:
        """Передає пакет і повертає підтвердження сервера."""
        return self._api.post("/measurements/batch", {"boot_id": self._boot_id, "records": records})


def register_device(owner: Api, source_id: int, name: str) -> dict:
    """Реєструє пристрій; ключ у відповіді сервер показує лише один раз."""
    body = {"serial_number": f"RW-{secrets.token_hex(4)}", "name": name}
    return owner.post(f"/sources/{source_id}/devices", body)


def read_state() -> dict:
    """Зчитує дані для входу, які створила програма check_features.py."""
    if not STATE_PATH.exists():
        raise SystemExit("Спершу виконайте: python check_features.py")
    return json.loads(STATE_PATH.read_text(encoding="utf-8"))
