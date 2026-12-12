import pytest

from device_recall_recurrence.survival import at, clustered_ci, km_curve


def test_km_matches_hand_calculation_with_censoring():
    # At risk 5, 4, (censored), 2, 1: S = 4/5 * 3/4 * 1/2 = 0.3
    obs = [("a", 1, True), ("b", 2, True), ("c", 3, False), ("d", 4, True), ("e", 5, False)]
    curve = km_curve(obs)
    assert at(curve, 0) == 0
    assert at(curve, 1) == pytest.approx(0.2)
    assert at(curve, 3) == pytest.approx(0.4)
    assert at(curve, 5) == pytest.approx(0.7)


def test_censoring_on_an_event_day_stays_at_risk_for_that_event():
    assert at(km_curve([("a", 2, True), ("b", 2, False)]), 2) == pytest.approx(0.5)


def test_interval_is_reproducible_and_wider_when_recalls_share_a_manufacturer():
    independent = [(str(i), 10, i % 2 == 0) for i in range(200)]
    clustered = [(str(i // 20 * 2 + i % 2), 10, i % 2 == 0) for i in range(200)]
    low, high = clustered_ci(independent, 10)
    assert clustered_ci(independent, 10) == (low, high)
    wide_low, wide_high = clustered_ci(clustered, 10)
    assert wide_high - wide_low > high - low
