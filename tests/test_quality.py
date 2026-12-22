from datetime import date
from decimal import Decimal

from radar.quality import RULES, SeriesRule, find_outliers, is_stale


def points(*values):
    return [(date(2026, 1, i + 1), Decimal(v)) for i, v in enumerate(values)]


def test_percent_change_outlier():
    rule = SeriesRule(max_age_days=10, max_change=Decimal("10"), mode="percent")
    assert find_outliers(points("5.00", "5.10", "7.00"), rule) == [date(2026, 1, 3)]


def test_absolute_change_handles_zero_and_negative():
    rule = SeriesRule(max_age_days=75, max_change=Decimal("3"), mode="absolute")
    assert find_outliers(points("0", "-0.5", "0.4"), rule) == []
    assert find_outliers(points("0.4", "5.0"), rule) == [date(2026, 1, 2)]


def test_points_are_compared_in_date_order():
    rule = SeriesRule(max_age_days=10, max_change=Decimal("10"), mode="percent")
    assert find_outliers(list(reversed(points("5", "5.1", "5.2"))), rule) == []


def test_staleness():
    rule = RULES["12"]
    today = date(2026, 12, 17)
    assert not is_stale(date(2026, 12, 16), today, rule)
    assert is_stale(date(2026, 11, 1), today, rule)
    assert is_stale(None, today, rule)


def test_every_series_has_a_rule():
    assert set(RULES) == {"12", "432", "1", "10813", "433", "189", "7326"}
