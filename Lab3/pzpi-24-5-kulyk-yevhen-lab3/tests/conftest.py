"""Спільні засоби тестів; потрібна окрема база TEST_DATABASE_URL."""

import os
import secrets
import tempfile
from collections.abc import Callable, Iterator

import pytest

# Налаштування задаються до імпорту застосунку, щоб не зачепити робочу базу.
os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
os.environ["SECRET_KEY"] = secrets.token_urlsafe(48)
os.environ["SCHEDULER_ENABLED"] = "false"
os.environ["BACKUP_DIR"] = tempfile.mkdtemp()
os.environ["CERTIFICATE_DIR"] = tempfile.mkdtemp()

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.database import get_engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base, SystemRole  # noqa: E402

API = "/api/v1"
PASSWORD = secrets.token_urlsafe(16)
REFERENCE_TABLES = {"calculation_settings", "tariffs", "appliance_types"}


@pytest.fixture(scope="session", autouse=True)
def database() -> None:
    """Створює структуру бази тими самими міграціями, що й у роботі."""
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(autouse=True)
def clean_tables(database: None) -> None:
    """Очищує дані перед кожним тестом."""
    tables = ", ".join(name for name in Base.metadata.tables if name not in REFERENCE_TABLES)
    with get_engine().begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def client() -> Iterator[TestClient]:
    """Клієнт без автентифікації."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def make_user(client: TestClient) -> Callable[[str], TestClient]:
    """Реєструє користувача й повертає клієнт із його маркером."""

    def create(name: str) -> TestClient:
        email = f"{name}@example.com"
        data = {"email": email, "password": PASSWORD, "full_name": name}
        assert client.post(f"{API}/auth/register", json=data).status_code == 201
        response = client.post(f"{API}/auth/login", json={"email": email, "password": PASSWORD})
        headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
        return TestClient(app, headers=headers)

    return create


@pytest.fixture
def owner(make_user: Callable[[str], TestClient]) -> TestClient:
    """Клієнт власника об'єкта."""
    return make_user("owner")


@pytest.fixture
def make_admin(make_user: Callable[[str], TestClient]) -> Callable[[SystemRole], TestClient]:
    """Створює користувача із системною роллю."""

    def create(role: SystemRole) -> TestClient:
        admin = make_user(role.value)
        statement = text("UPDATE users SET system_role = :role WHERE email = :email")
        with get_engine().begin() as connection:
            connection.execute(statement, {"role": role, "email": f"{role.value}@example.com"})
        return admin

    return create


@pytest.fixture
def data_admin(make_admin: Callable[[SystemRole], TestClient]) -> TestClient:
    """Клієнт адміністратора предметних даних."""
    return make_admin(SystemRole.DATA_ADMIN)


@pytest.fixture
def system_admin(make_admin: Callable[[SystemRole], TestClient]) -> TestClient:
    """Клієнт системного адміністратора."""
    return make_admin(SystemRole.SYSTEM_ADMIN)


@pytest.fixture
def site_id(owner: TestClient) -> int:
    """Об'єкт власника."""
    return owner.post(f"{API}/sites", json={"name": "Оселя"}).json()["id"]


@pytest.fixture
def source_id(owner: TestClient, site_id: int) -> int:
    """Джерело живлення власника."""
    data = {
        "name": "Павербанк",
        "nominal_energy_wh": 74,
        "usable_energy_wh": 60,
        "output_voltage_v": 5,
    }
    return owner.post(f"{API}/sites/{site_id}/sources", json=data).json()["id"]


@pytest.fixture
def device(owner: TestClient, source_id: int) -> dict:
    """Зареєстрований пристрій разом із ключем."""
    data = {"serial_number": "RW-0001", "name": "Вимірювач"}
    return owner.post(f"{API}/sources/{source_id}/devices", json=data).json()


@pytest.fixture
def device_headers(device: dict) -> dict[str, str]:
    """Заголовки автентифікації пристрою."""
    return {"X-Device-Serial": device["serial_number"], "X-Device-Key": device["device_key"]}
