"""Пояснення прогнозу природною мовою.

LLM лише переказує готові факти. Відповідь із невідомим числом або без
обов'язкового посилання замінюється шаблоном, складеним із тих самих фактів.
"""

import logging
import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import llm
from app.models import Calibration, Device, ExplanationSource, Forecast, Locale
from app.services.common import save

logger = logging.getLogger(__name__)

REFERENCE_PATTERN = re.compile(r"\[([a-z]+:[a-z0-9]+)\]")
NUMBER_PATTERN = re.compile(r"\d+(?:[.,]\d+)?")

INSTRUCTIONS = {
    Locale.UK: (
        "Поясни власникові резервного джерела живлення прогноз часу його роботи. "
        "Пиши українською, 3–5 речень, без списків. Використовуй лише надані факти, "
        "не обчислюй і не додавай нових чисел. Після кожного твердження наведи "
        "посилання з факту у квадратних дужках без змін. Використай усі посилання."
    ),
    Locale.EN: (
        "Explain the runtime forecast to the owner of a backup power source. "
        "Write 3-5 sentences in English without lists. Use only the given facts, "
        "do not calculate or add numbers. After each statement, copy the reference "
        "of the fact in square brackets. Use every reference."
    ),
}

TEXTS = {
    "forecast": {
        Locale.UK: "Прогнозований час роботи – {minutes} хв, імовірний інтервал – від {lower} "
        "до {upper} хв.",
        Locale.EN: "The predicted runtime is {minutes} min, the likely interval is from {lower} "
        "to {upper} min.",
    },
    "load": {
        Locale.UK: "Середня потужність навантаження – {power} Вт.",
        Locale.EN: "The average load power is {power} W.",
    },
    "energy_tests": {
        Locale.UK: "Опорну енергію {energy} Вт·год визначено за сумірними тестами: {count}.",
        Locale.EN: "The reference energy of {energy} Wh is based on comparable tests: {count}.",
    },
    "energy_preliminary": {
        Locale.UK: "Прогноз попередній: опорну енергію {energy} Вт·год узято з опису джерела, "
        "бо сумірних тестів недостатньо.",
        Locale.EN: "The forecast is preliminary: the reference energy of {energy} Wh comes from "
        "the source description because there are too few comparable tests.",
    },
    "session": {
        Locale.UK: "Від початку сеансу віддано {energy} Вт·год; дані охоплюють {share} % його "
        "тривалості.",
        Locale.EN: "The session has delivered {energy} Wh; the data cover {share}% of its "
        "duration.",
    },
    "calibration": {
        Locale.UK: "Вимірювання спираються на калібрування від {date}.",
        Locale.EN: "The measurements rely on the calibration of {date}.",
    },
    "no_calibration": {
        Locale.UK: "Пристрій не калібровано, тому облік енергії може бути менш точним.",
        Locale.EN: "The device is not calibrated, so energy metering may be less accurate.",
    },
    "charge_not_confirmed": {
        Locale.UK: "Повний заряд джерела перед початком роботи не підтверджено.",
        Locale.EN: "A full charge before the start has not been confirmed.",
    },
    "data_gaps": {
        Locale.UK: "Через прогалини в даних прогноз ненадійний.",
        Locale.EN: "Gaps in the data make the forecast unreliable.",
    },
    "reference_exceeded": {
        Locale.UK: "Джерело вже віддало щонайменше стільки енергії, скільки від нього очікували.",
        Locale.EN: "The source has already delivered at least as much energy as expected.",
    },
}

DISCLAIMER = {
    Locale.UK: "Це оцінка, а не точне вимірювання заряду або зносу джерела.",
    Locale.EN: "This is an estimate, not an exact measurement of the charge or wear.",
}


@dataclass(frozen=True)
class Fact:
    """Твердження про прогноз і запис, на якому воно ґрунтується."""

    reference: str
    text: str

    def __str__(self) -> str:
        return f"{self.text} [{self.reference}]"


def _format(value: float, locale: Locale, digits: int = 0) -> str:
    text = f"{value:.{digits}f}"
    return text.replace(".", ",") if locale is Locale.UK else text


def _get_calibration(db: Session, source_id: int) -> Calibration | None:
    """Повертає останнє калібрування чинного пристрою джерела."""
    return db.scalar(
        select(Calibration)
        .join(Device, Device.id == Calibration.device_id)
        .where(Device.source_id == source_id, Device.revoked_at.is_(None))
        .order_by(Calibration.performed_at.desc())
        .limit(1)
    )


def collect_facts(db: Session, forecast: Forecast, locale: Locale) -> list[Fact]:
    """Готує факти без імен, адрес і назв, які ввів користувач."""

    def add(reference: str, key: str, **values: str) -> None:
        facts.append(Fact(reference, TEXTS[key][locale].format(**values)))

    facts: list[Fact] = []
    add(
        f"forecast:{forecast.id}",
        "forecast",
        minutes=_format(forecast.predicted_minutes, locale),
        lower=_format(forecast.lower_minutes, locale),
        upper=_format(forecast.upper_minutes, locale),
    )
    load_reference = f"profile:{forecast.load_profile_id}" if forecast.load_profile_id else "load:w"
    add(load_reference, "load", power=_format(forecast.average_power_w, locale, 1))
    add(
        f"source:{forecast.source_id}",
        "energy_preliminary" if forecast.is_preliminary else "energy_tests",
        energy=_format(forecast.reference_energy_wh, locale, 1),
        count=str(forecast.reference_test_count),
    )
    if forecast.session_id is not None:
        add(
            f"session:{forecast.session_id}",
            "session",
            energy=_format(forecast.delivered_energy_wh, locale, 1),
            # Без округлення догори: 99,96 % не означає повних даних.
            share=_format(int(forecast.completeness * 1000) / 10, locale, 1),
        )
    calibration = _get_calibration(db, forecast.source_id)
    if calibration is None:
        add("calibration:none", "no_calibration")
    else:
        date = f"{calibration.performed_at:%d.%m.%Y}"
        add(f"calibration:{calibration.id}", "calibration", date=date)
    for warning in forecast.warnings:
        if warning != "too_few_tests":
            add(f"warning:{warning.replace('_', '')}", warning)
    return facts


def is_grounded(answer: str, facts: list[Fact]) -> bool:
    """Звіряє числа й посилання у відповіді з вихідними фактами."""
    known_numbers = {
        number.replace(",", ".") for fact in facts for number in NUMBER_PATTERN.findall(fact.text)
    }
    answer_text = REFERENCE_PATTERN.sub("", answer)
    numbers = {number.replace(",", ".") for number in NUMBER_PATTERN.findall(answer_text)}
    references = set(REFERENCE_PATTERN.findall(answer))
    return numbers <= known_numbers and references == {fact.reference for fact in facts}


def explain(db: Session, forecast: Forecast, locale: Locale) -> Forecast:
    """Зберігає перевірене пояснення LLM або пояснення за шаблоном."""
    facts = collect_facts(db, forecast, locale)
    text = "\n".join(map(str, facts))
    source = ExplanationSource.TEMPLATE
    # Звільняє з'єднання з БД на час очікування зовнішнього сервісу.
    db.commit()
    try:
        answer = llm.complete(INSTRUCTIONS[locale], text)
    except llm.LlmUnavailableError as error:
        logger.warning("LLM service is unavailable: %s", error)
    else:
        if is_grounded(answer, facts):
            text, source = answer, ExplanationSource.LLM
        else:
            logger.warning("LLM answer for forecast %s was rejected", forecast.id)
    forecast.explanation = f"{text}\n{DISCLAIMER[locale]}"
    forecast.explanation_source = source
    return save(db, forecast)
