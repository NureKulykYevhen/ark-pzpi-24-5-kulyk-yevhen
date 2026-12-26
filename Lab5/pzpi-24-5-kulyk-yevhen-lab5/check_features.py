"""Наскрізна перевірка функцій MF-1 – MF-12 на розгорнутій системі.

Створює власних користувачів, порівнює відповіді сервера зі значеннями, обчисленими
за формулами документа Vision & Scope, і зберігає дані для входу у state.json. Триває близько двох хвилин.
"""

import json
import secrets
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from math import hypot, isclose

from client import (
    STATE_PATH,
    Api,
    ApiError,
    Device,
    compose,
    log_in,
    register,
    register_device,
    use_utf8,
)

LIVE_RECORD_S = 5
# Стільки часу має лишитися джерелу за прогнозом на початку спостереження.
REMAINING_MINUTES = 1
OFFLINE_WAIT_S = 150


class Report:
    """Показує результати перевірок і рахує невдалі."""

    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0

    def title(self, text: str) -> None:
        print(f"\n{text}")

    def check(self, name: str, is_successful: bool, details: object = "") -> None:
        self.passed += is_successful
        self.failed += not is_successful
        mark = "[+]" if is_successful else "[ПОМИЛКА]"
        print(f"  {mark} {name}{f': {details}' if details != '' else ''}")


def error_status(action: Callable[[], object]) -> int:
    """Повертає код помилки, з яким сервер відхилив дію, або 0."""
    try:
        action()
    except ApiError as error:
        return error.status
    return 0


def is_close(first: float, second: float) -> bool:
    return isclose(first, second, rel_tol=0.01)


class FeatureCheck:
    """Послідовний сценарій: кожен крок використовує дані попередніх."""

    def __init__(self, report: Report) -> None:
        self.report = report
        self.now = datetime.now(UTC)
        self.domain = f"demo-{secrets.token_hex(3)}.example.com"
        self.password = secrets.token_urlsafe(12)

    def run(self) -> None:
        self.prepare_users()
        self.check_inventory()
        with self.short_offline_limit():
            self.check_calculations()
        self.check_client_data()
        self.check_administration()
        self.check_backup()
        self.save_state()

    @contextmanager
    def short_offline_limit(self) -> Iterator[None]:
        """На час перевірки зменшує строк, після якого пристрій вважається втраченим."""
        path = "/admin/settings/device_offline_minutes"
        values = {item["key"]: item["value"] for item in self.data_admin.get("/admin/settings")}
        self.data_admin.patch(path, {"value": 1})
        try:
            yield
        finally:
            self.data_admin.patch(path, {"value": values["device_offline_minutes"]})

    def check_calculations(self) -> None:
        self.start_silent_device()
        self.check_measurements()
        self.check_preliminary_forecast()
        self.check_control_tests()
        self.check_energy()
        self.check_forecast()
        self.check_outage()
        self.check_events()

    def log_in(self, name: str) -> Api:
        return log_in(f"{name}@{self.domain}", self.password)

    def prepare_users(self) -> None:
        roles = {"owner": None, "viewer": None, "data": "data_admin", "system": "system_admin"}
        for name, role in roles.items():
            register(self.domain, self.password, name, role)
        self.owner, self.viewer = self.log_in("owner"), self.log_in("viewer")
        self.data_admin, self.system_admin = self.log_in("data"), self.log_in("system")

    def check_inventory(self) -> None:
        self.report.title("MF-1. Облік об'єктів, джерел, пристроїв і навантажень")
        owner = self.owner
        self.site_id = owner.post("/sites", {"name": "Оселя"})["id"]
        self.source_id = self.create_source("Павербанк 20 000 мА·год")
        self.report.check(
            "друге джерело понад обмеження базового тарифу відхилено",
            error_status(lambda: self.create_source("Зайве джерело")) == 409,
            "код 409",
        )
        owner_id = owner.get("/users/me")["id"]
        self.system_admin.patch(f"/admin/users/{owner_id}", {"tariff_code": "premium"})
        self.iot_source_id = self.create_source("Павербанк IoT-клієнта")
        self.report.check("після зміни тарифу додано друге джерело", True)

        self.device_data = register_device(owner, self.source_id, "Замінник пристрою")
        self.device = Device(self.device_data["serial_number"], self.device_data["device_key"])
        calibration = {"performed_at": (self.now - timedelta(days=30)).isoformat()}
        owner.post(f"/devices/{self.device_data['id']}/calibrations", calibration)
        router = self.create_appliance("Маршрутизатор", 9)
        lamp = self.create_appliance("Лампа", 5)
        items = [
            {"appliance_id": router, "start_minute": 0, "duration_minutes": 60},
            {"appliance_id": lamp, "start_minute": 30, "duration_minutes": 30},
        ]
        path = f"/sites/{self.site_id}/load-profiles"
        self.profile_id = owner.post(path, {"name": "Вечір", "items": items})["id"]
        self.report.check("створено пристрій, калібрування, два прилади та профіль", True)

        member = {"email": f"viewer@{self.domain}", "role": "viewer"}
        site_path = f"/sites/{self.site_id}"
        self.report.check(
            "сторонній користувач не бачить об'єкта",
            error_status(lambda: self.viewer.get(site_path)) == 404,
            "код 404",
        )
        owner.put(f"{site_path}/members", member)
        is_visible = self.viewer.get(site_path)["id"] == self.site_id
        change_status = error_status(lambda: self.viewer.patch(site_path, {"name": "Інша"}))
        self.report.check(
            "глядач читає дані, але не змінює їх",
            is_visible and change_status == 403,
            "код 403",
        )

    def create_source(self, name: str) -> int:
        body = {
            "name": name,
            "nominal_energy_wh": 74,
            "usable_energy_wh": 60,
            "output_voltage_v": 5,
        }
        return self.owner.post(f"/sites/{self.site_id}/sources", body)["id"]

    def create_appliance(self, name: str, power_w: float) -> int:
        body = {"name": name, "power_w": power_w}
        return self.owner.post(f"/sites/{self.site_id}/appliances", body)["id"]

    def start_silent_device(self) -> None:
        """Пристрій другого джерела передає один запис і замовкає."""
        data = register_device(self.owner, self.iot_source_id, "Пристрій без зв'язку")
        device = Device(data["serial_number"], data["device_key"])
        device.send(device.build(datetime.now(UTC) - timedelta(minutes=1), 1))

    def check_measurements(self) -> None:
        self.report.title("MF-2. Приймання вимірювань")
        records = self.device.build(self.now - timedelta(days=20), 60)
        first, repeated = self.device.send(records), self.device.send(records)
        self.report.check("прийнято пакет із 60 записів", first["inserted"] == 60)
        self.report.check(
            "повторний пакет не створив дублікатів",
            repeated["inserted"] == 0 and repeated["duplicates"] == 60,
            f"повторів {repeated['duplicates']}",
        )
        stranger = Device(self.device_data["serial_number"], "wrong-key")
        self.report.check(
            "запис із неправильним ключем пристрою відхилено",
            error_status(lambda: stranger.send(records)) == 401,
            "код 401",
        )
        start = self.now - timedelta(days=19)
        self.device.send(self.device.build(start, 1, power_w=50))
        path = f"/sources/{self.source_id}/measurements?limit=1&from={start:%Y-%m-%dT%H:%M:%SZ}"
        saved = self.owner.get(path)["items"][0]
        self.report.check("струм 10 А понад межу давача позначено недостовірним", not saved["is_valid"])

    def check_preliminary_forecast(self) -> None:
        self.report.title("MF-4. Прогноз без контрольних тестів")
        forecast = self.create_forecast(power_w=10)
        # 60 Вт·год, які вказав користувач, поділено на 10 Вт.
        self.report.check(
            "прогноз попередній і спирається на опис джерела",
            forecast["is_preliminary"] and is_close(forecast["predicted_minutes"], 360),
            f"{forecast['predicted_minutes']:.0f} хв, невизначеність "
            f"{forecast['relative_uncertainty']:.0%}",
        )

    def create_forecast(self, **load) -> dict:
        path = f"/sources/{self.source_id}/forecasts"
        return self.owner.post(path, {"is_fully_charged": True, **load})

    def run_test(self, days_ago: int, minutes: int, power_w: float) -> dict:
        """Проводить повний контрольний тест у минулому."""
        start = self.now - timedelta(days=days_ago)
        self.device.send(self.device.build(start, minutes, power_w=power_w))
        body = {
            "kind": "control_test",
            "started_at": start.isoformat(),
            "ended_at": (start + timedelta(minutes=minutes)).isoformat(),
            "is_fully_charged": True,
            "is_full_discharge": True,
        }
        return self.owner.post(f"/sources/{self.source_id}/sessions", body)

    def check_control_tests(self) -> None:
        self.report.title("MF-6. Контрольні тести та їх порівняння")
        other = self.run_test(9, 90, 20)
        for days_ago, power_w in ((8, 10.2), (7, 10.0), (6, 9.9)):
            self.run_test(days_ago, 180, power_w)
        condition = self.owner.get(f"/sources/{self.source_id}/condition")
        compared = [test["session_id"] for test in condition["tests"]]
        self.report.check(
            "тест із потужністю 20 Вт не порівнюється з тестами близько 10 Вт",
            len(compared) == 3 and other["id"] not in compared,
            f"сумірних тестів {len(compared)}",
        )
        # Медіана значень 30,6, 30,0 і 29,7 Вт·год.
        self.report.check(
            "опорна енергія дорівнює медіані сумірних тестів",
            is_close(condition["reference_energy_wh"], 30.0),
            f"{condition['reference_energy_wh']:.1f} Вт·год",
        )

    def check_energy(self) -> None:
        self.report.title("MF-3. Віддана енергія та повнота даних")
        start = self.now - timedelta(days=5)
        # Година роботи з перервою у зв'язку: немає записів за хвилини 30–44.
        self.device.send(self.device.build(start, 30, power_w=12))
        self.device.send(self.device.build(start + timedelta(minutes=45), 15, power_w=8))
        ended_at = start + timedelta(hours=1)
        body = {"kind": "other", "started_at": start.isoformat(), "ended_at": ended_at.isoformat()}
        session = self.owner.post(f"/sources/{self.source_id}/sessions", body)
        summary = self.owner.get(f"/sessions/{session['id']}/summary")
        self.report.check(
            "енергія за формулою (1): 12 · 0,5 + 8 · 0,25 = 8 Вт·год",
            is_close(summary["energy_wh"], 8),
            f"{summary['energy_wh']:.2f} Вт·год",
        )
        self.report.check(
            "повнота за формулою (2): 45 / 60 = 75 %",
            is_close(summary["completeness"], 0.75),
            f"{summary['completeness']:.0%}",
        )

    def check_forecast(self) -> None:
        self.report.title("MF-4. Прогноз автономії за контрольними тестами")
        forecast = self.create_forecast(power_w=10)
        self.report.check(
            "стале навантаження 10 Вт: 30 / 10 = 3 год",
            is_close(forecast["predicted_minutes"], 180) and not forecast["is_preliminary"],
            f"{forecast['predicted_minutes']:.0f} хв",
        )
        # Формула (4) за нульової відданої енергії; розкид тестів менший за похибку обліку.
        uncertainty = hypot(0.02, 0.05)
        lower, upper = 180 * (1 - 2 * uncertainty), 180 * (1 + 2 * uncertainty)
        self.report.check(
            "інтервал за формулою (4)",
            is_close(forecast["lower_minutes"], lower)
            and is_close(forecast["upper_minutes"], upper),
            f"від {forecast['lower_minutes']:.0f} до {forecast['upper_minutes']:.0f} хв",
        )
        # Два цикли по 11,5 Вт·год, потім 4,5 Вт·год за 30 хв і 2,5 Вт·год за потужності 14 Вт.
        expected = 2 * 60 + 30 + 2.5 / 14 * 60
        forecast = self.create_forecast(load_profile_id=self.profile_id)
        self.report.check(
            "змінний профіль «Вечір»",
            is_close(forecast["predicted_minutes"], expected),
            f"{forecast['predicted_minutes']:.0f} хв",
        )
        unconfirmed = self.create_forecast(power_w=10, is_fully_charged=False)
        self.report.check(
            "без підтвердження повного заряду прогноз ненадійний",
            not unconfirmed["is_reliable"],
            ", ".join(unconfirmed["warnings"]),
        )

    def check_outage(self) -> None:
        """Відтворює кінець розряду в реальному часі, щоб порівняти прогноз із фактом."""
        self.report.title("MF-5. Журнал відключень")
        # Відключення почалося в минулому: джерело встигло віддати майже всю енергію.
        minutes = 180 - REMAINING_MINUTES
        start = datetime.now(UTC) - timedelta(minutes=minutes)
        self.device.send(self.device.build(start - timedelta(minutes=1), 1))
        self.device.send(self.device.build(start, minutes, is_mains_present=False))
        outage = self.owner.get(f"/sites/{self.site_id}/outages")["items"][0]
        session = self.owner.get(f"/sources/{self.source_id}/sessions")["items"][0]
        self.report.check(
            "відключення створено за даними пристрою і пов'язано із сеансом",
            outage["origin"] == "device" and session["outage_id"] == outage["id"],
        )
        session_path = f"/sessions/{session['id']}"
        self.owner.patch(session_path, {"is_fully_charged": True})
        forecast = self.create_forecast()
        self.explain(forecast["id"])
        self.watch_discharge()

        ended_at = datetime.now(UTC)
        self.device.send(self.device.build(ended_at, 1, duration_s=1))
        outage = self.owner.get(f"/sites/{self.site_id}/outages")["items"][0]
        self.report.title("MF-5 і MF-7. Завершення відключення, прогноз і факт")
        self.report.check("після відновлення мережі відключення завершено", bool(outage["ended_at"]))
        self.owner.patch(session_path, {"is_full_discharge": True})
        forecast = self.owner.get(f"/forecasts/{forecast['id']}")
        created_at = datetime.fromisoformat(forecast["created_at"])
        actual = (ended_at - created_at).total_seconds() / 60
        error = forecast["predicted_minutes"] / actual - 1
        self.report.check(
            "похибку прогнозу обчислено і збережено",
            is_close(forecast["actual_minutes"], actual)
            and isclose(forecast["relative_error"], error, abs_tol=0.01),
            f"прогноз {forecast['predicted_minutes']:.2f} хв, "
            f"факт {forecast['actual_minutes']:.2f} хв, похибка {forecast['relative_error']:+.0%}",
        )

    def explain(self, forecast_id: int) -> None:
        self.report.title("MF-8. Пояснення прогнозу")
        for locale, word in (("en", "forecast"), ("uk", "Прогнозований")):
            self.owner.patch("/users/me", {"locale": locale})
            result = self.owner.post(f"/forecasts/{forecast_id}/explanation")
            text = result["explanation"]
            references = ("[load:", f"[forecast:{forecast_id}]", "[calibration:", "[session:")
            self.report.check(
                f"пояснення мовою {locale} посилається на вихідні дані",
                word in text and all(reference in text for reference in references),
                f"джерело – {result['explanation_source']}",
            )
        print("\n".join(f"      {line}" for line in text.splitlines()))

    def watch_discharge(self) -> None:
        """Передає записи в реальному часі, доки джерело не «розрядиться»."""
        print(f"\n  Передавання записів наживо, близько {REMAINING_MINUTES * 60} с...")
        finish = time.monotonic() + REMAINING_MINUTES * 60
        while time.monotonic() < finish:
            time.sleep(LIVE_RECORD_S)
            start = datetime.now(UTC) - timedelta(seconds=LIVE_RECORD_S)
            live = self.device.build(start, 1, duration_s=LIVE_RECORD_S, is_mains_present=False)
            self.device.send(live)

    def check_events(self) -> None:
        self.report.title("MF-9. Події для сповіщень")
        self.run_test(1, 120, 10.0)
        print("  Очікування події про втрату зв'язку...")
        finish = time.monotonic() + OFFLINE_WAIT_S
        while "device_offline" not in self.read_events() and time.monotonic() < finish:
            time.sleep(LIVE_RECORD_S)
        events = self.read_events()
        for event, name in (
            ("outage_started", "початок відключення"),
            ("outage_ended", "завершення відключення"),
            ("low_runtime", "малий залишок часу"),
            ("device_offline", "втрата зв'язку з пристроєм"),
            ("test_degradation", "погіршення результату тесту"),
        ):
            self.report.check(name, events.count(event) == 1, event)

    def read_events(self) -> list[str]:
        events = self.owner.get(f"/sites/{self.site_id}/events?limit=100")["items"]
        return [event["type"] for event in events]

    def check_client_data(self) -> None:
        self.report.title("MF-10 і MF-11. Дані для клієнтів наступних випусків")
        source_path = f"/sources/{self.source_id}"
        lists = {
            "агрегати за годину": f"{source_path}/aggregates?period=hour",
            "агрегати за добу": f"{source_path}/aggregates?period=day",
            "сеанси й тести": f"{source_path}/sessions",
            "прогнози": f"{source_path}/forecasts",
            "журнал відключень": f"/sites/{self.site_id}/outages",
            "профілі навантаження": f"/sites/{self.site_id}/load-profiles",
        }
        counts = {name: self.viewer.get(path)["total"] for name, path in lists.items()}
        details = ", ".join(f"{name} – {count}" for name, count in counts.items())
        self.report.check("глядач отримав усі списки через API", all(counts.values()), details)
        outage = {
            "started_at": (self.now - timedelta(days=3)).isoformat(),
            "ended_at": (self.now - timedelta(days=3, hours=-2)).isoformat(),
        }
        saved = self.owner.post(f"/sites/{self.site_id}/outages", outage)
        self.report.check("відключення внесено вручну", saved["origin"] == "manual")
        print("  [–] вебклієнт (випуск 1.1) і мобільний клієнт (випуск 1.2) не реалізовано")

    def check_administration(self) -> None:
        self.report.title("MF-12. Адміністрування")
        data, system = self.data_admin, self.system_admin
        statuses = [error_status(lambda: self.owner.get("/admin/users"))]
        statuses.append(error_status(lambda: data.get("/admin/users")))
        self.report.check("без потрібної ролі доступ заборонено", statuses == [403, 403], "код 403")

        user = system.get(f"/admin/users?query=viewer@{self.domain}")["items"][0]
        system.patch(f"/admin/users/{user['id']}", {"is_active": False})
        blocked = error_status(lambda: self.viewer.get("/users/me"))
        system.patch(f"/admin/users/{user['id']}", {"is_active": True})
        self.report.check("блокування одразу завершило сеанс користувача", blocked == 401, "код 401")

        path = "/admin/settings/low_runtime_minutes"
        rejected = error_status(lambda: data.patch(path, {"value": 0}))
        self.report.check("параметр обчислень поза межами відхилено", rejected == 422, "код 422")

        catalog = data.get("/admin/appliance-types/export?format=json")
        content = json.dumps(catalog, ensure_ascii=False)
        importer = Api({**data.headers, "Content-Type": "text/plain; charset=utf-8"})
        result = importer.post("/admin/appliance-types/import?format=json", content)
        self.report.check(
            "довідник приладів експортовано й імпортовано",
            result == {"created": 0, "updated": len(catalog)},
            f"записів {len(catalog)}",
        )
        table = self.owner.get(f"/sources/{self.source_id}/measurements/export?format=csv")
        total = self.owner.get(f"/sources/{self.source_id}/measurements?limit=1")["total"]
        rows = len(table.strip().splitlines()) - 1
        self.report.check("вимірювання експортовано у CSV", rows == total, f"рядків {rows}")

        certificate = system.get("/admin/certificate")
        self.report.check(
            "строк дії сертифіката контролюється",
            not certificate["needs_renewal"],
            f"лишилося {certificate['days_left']} діб",
        )
        status = system.get("/admin/status")
        self.report.check(
            "стан системи доступний адміністраторові",
            status["users"] >= 4,
            f"користувачів {status['users']}, записів за добу {status['measurements_last_day']}, "
            f"база {status['database_size_bytes'] / 2**20:.0f} МБ",
        )

    def check_backup(self) -> None:
        """Псує дані після створення копії та перевіряє, що відновлення їх повертає."""
        system = self.system_admin
        backup = system.post("/admin/backups")
        self.owner.request("DELETE", f"/sites/{self.site_id}")
        is_deleted = error_status(lambda: self.owner.get(f"/sites/{self.site_id}")) == 404
        system.post(f"/admin/backups/{backup['name']}/restore")
        # Копія не містить сеансів користувачів, тому потрібен новий вхід.
        self.owner, self.system_admin = self.log_in("owner"), self.log_in("system")
        site = self.owner.get(f"/sites/{self.site_id}")
        self.report.check(
            "вилучений об'єкт відновлено з резервної копії",
            is_deleted and site["name"] == "Оселя",
            f"копія {backup['size_bytes'] / 1024:.0f} КБ",
        )
        actions = {item["action"] for item in self.system_admin.get("/admin/audit-log")["items"]}
        self.report.check(
            "журнал дій містить створення копії та відновлення",
            {"backup_created", "backup_restored"} <= actions,
        )

    def save_state(self) -> None:
        state = {
            "domain": self.domain,
            "password": self.password,
            "site_id": self.site_id,
            "source_id": self.source_id,
            "iot_source_id": self.iot_source_id,
            "load_profile_id": self.profile_id,
        }
        STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")


def main() -> None:
    use_utf8()
    compose("ps")
    report = Report()
    FeatureCheck(report).run()
    print(f"\nУспішних перевірок: {report.passed}, невдалих: {report.failed}")
    raise SystemExit(report.failed > 0)


if __name__ == "__main__":
    main()
