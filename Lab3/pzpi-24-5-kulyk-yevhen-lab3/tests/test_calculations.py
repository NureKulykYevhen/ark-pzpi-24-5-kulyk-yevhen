"""Тести математичних методів без бази даних."""

import pytest

from app.services.calculations import (
    ApplianceUse,
    completeness,
    constant_load,
    delivered_energy_wh,
    predict_runtime,
    profile_load,
    reference_energy,
    relative_change,
    runtime_minutes,
)


def test_energy_and_completeness():
    # 10 Вт упродовж години становлять 10 Вт·год.
    assert delivered_energy_wh(10 * 3600) == pytest.approx(10)
    assert completeness(90, 100) == pytest.approx(0.9)
    assert completeness(110, 100) == 1
    assert completeness(0, 0) == 0


def test_forecast_matches_vision_and_scope_example():
    runtime = predict_runtime(constant_load(5, 0.05), 30, 0.05, 10, 0.02)
    assert runtime.minutes == pytest.approx(240)
    assert runtime.uncertainty == pytest.approx(0.091, abs=0.001)
    # Від 3 год 16 хв до 4 год 44 хв.
    assert runtime.lower_minutes == pytest.approx(196, abs=1)
    assert runtime.upper_minutes == pytest.approx(284, abs=1)


def test_exhausted_reference_energy_gives_zero_with_upper_bound():
    runtime = predict_runtime(constant_load(5, 0.05), 30, 0.05, 31, 0.02)
    assert (runtime.minutes, runtime.lower_minutes) == (0, 0)
    assert runtime.upper_minutes > 0


def test_overlapping_appliances_are_summed():
    router = ApplianceUse(1, 10, 0.1, 0, 60)
    lamp = ApplianceUse(2, 5, 0.1, 30, 60)
    load = profile_load([router, lamp])
    assert [(item.duration_minutes, item.power_w) for item in load.segments] == [
        (30, 10),
        (30, 15),
        (30, 5),
    ]
    assert load.cycle_energy_wh == pytest.approx(15)
    # Похибки 1 і 0,5 Вт·год незалежні: √(1² + 0,5²) / 15.
    assert load.uncertainty == pytest.approx(1.25**0.5 / 15)


def test_variable_profile_repeats_and_starts_from_offset():
    load = profile_load([ApplianceUse(1, 10, 0, 0, 60), ApplianceUse(2, 20, 0, 60, 60)])
    # Цикл віддає 30 Вт·год за 120 хв, решту 5 Вт·год – перший проміжок за 30 хв.
    assert runtime_minutes(load, 35) == pytest.approx(150)
    # Зі зсувом 90 хв спершу лишається 30 хв по 20 Вт, а далі 10 Вт.
    assert runtime_minutes(load, 15, offset_minutes=90) == pytest.approx(60)


def test_idle_interval_extends_runtime():
    load = profile_load([ApplianceUse(1, 10, 0, 0, 60), ApplianceUse(1, 10, 0, 120, 60)])
    assert runtime_minutes(load, 15) == pytest.approx(150)


def test_reference_energy_is_median_with_minimal_uncertainty():
    assert reference_energy([30, 28, 50], 0.02)[0] == 30
    assert reference_energy([30, 30, 30], 0.02) == (30, 0.02)


def test_relative_change_has_interval():
    change, margin = relative_change(30, 24, 0.02)
    assert change == pytest.approx(-0.2)
    assert margin == pytest.approx(2 * 0.8 * 0.02 * 2**0.5)
