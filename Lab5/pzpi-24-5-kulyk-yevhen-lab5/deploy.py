"""Розгортає систему в Docker: створює секрети, запускає сервіси й перевіряє їхню готовність."""

import argparse
import re
import secrets
from pathlib import Path

from client import CERTIFICATE_PATH, ROOT, Api, compose, read_settings, use_utf8

ENV_PATH = ROOT / ".env"
EXAMPLE_PATH = ROOT / ".env.example"


def create_settings(server_dir: Path | None) -> None:
    """Створює .env із випадковими секретами; наявний файл не змінює."""
    if ENV_PATH.exists():
        print("Файл .env уже є, його значення збережено")
        return
    values = {
        "POSTGRES_PASSWORD": secrets.token_urlsafe(24),
        "SECRET_KEY": secrets.token_urlsafe(48),
    }
    if server_dir:
        values["SERVER_DIR"] = server_dir.resolve().as_posix()
    text = EXAMPLE_PATH.read_text(encoding="utf-8")
    for key, value in values.items():
        text = re.sub(rf"^{key}=.*$", lambda _: f"{key}={value}", text, flags=re.MULTILINE)
    ENV_PATH.write_text(text, encoding="utf-8")
    print("Створено .env з новими секретами")


def save_certificate() -> None:
    """Зберігає сертифікат сервера, якому довірятимуть IoT-клієнт і програми перевірки."""
    certificate = compose("exec", "-T", "proxy", "cat", "/etc/nginx/certificates/server.crt")
    CERTIFICATE_PATH.write_text(certificate, encoding="ascii")


def main() -> None:
    use_utf8()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", type=Path, help="папка серверної частини (Lab3)")
    create_settings(parser.parse_args().server)
    print("Запуск контейнерів...")
    compose("up", "--build", "--detach", "--wait", "--wait-timeout", "300")
    save_certificate()
    Api().request("GET", "/health", prefix="")
    print(compose("ps", "--all", "--format", "table {{.Service}}\t{{.Status}}\t{{.Ports}}"))
    print(f"Система працює: https://localhost:{read_settings()['HTTPS_PORT']}/docs")


if __name__ == "__main__":
    main()
