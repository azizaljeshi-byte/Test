import pandas as pd

from stockwatch.chart_reader_patterns import BOB, base_on_base

D = pd.Timestamp


def flat(start="2026-03-06", pivot=55.0, low=52.0, htf=False):
    return dict(start=D(start), end=D("2026-04-10"), pivot=pivot, low=low, htf=htf, brk=None)


FIRST = dict(name="cup with handle #1", pivot=50.0, brk=D("2026-02-06"))
PULLBACK = [(D("2026-02-13"), D("2026-04-03"), -0.12)]


def test_second_base_just_above_first_in_a_pullback_is_marked():
    b = base_on_base(flat(), [FIRST], PULLBACK)
    assert b and b["name"] == "cup with handle #1" and round(b["adv"]) == 10 and not b["near"]


def test_no_market_pullback_means_no_mark():
    assert base_on_base(flat(), [FIRST], []) is None
    assert base_on_base(flat(), [FIRST], [(D("2026-02-13"), D("2026-04-03"), -0.04)]) is None


def test_big_gain_from_first_pivot_is_not_base_on_base():
    assert base_on_base(flat(pivot=70.0, low=66.0), [FIRST], PULLBACK) is None


def test_gain_between_20_and_30_percent_is_kept_and_flagged():
    b = base_on_base(flat(pivot=62.0, low=58.0), [FIRST], PULLBACK)
    assert b and b["near"] and "20% to 30%" in b["near"][0]


def test_base_that_sags_far_under_the_first_pivot_is_not_marked():
    assert base_on_base(flat(pivot=52.0, low=40.0), [FIRST], PULLBACK) is None


def test_old_first_base_or_high_tight_flag_is_not_marked():
    old = dict(FIRST, brk=D("2025-02-07"))
    assert base_on_base(flat(), [old], PULLBACK) is None
    assert base_on_base(flat(htf=True), [FIRST], PULLBACK) is None


def test_working_numbers_are_locked():
    assert BOB["adv"] == 0.3 and BOB["sag"] == 0.1 and BOB["market"] == 0.08 and BOB["within"] == 26
