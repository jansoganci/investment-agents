"""Split or distribution? Judged by the issuer's own share counts (Yahoo audit F-04). No ticker is named in the code."""
import pytest

from shared.sec import events
from shared.sec.facts import Facts
from tests.fixtures.loader import sec_facts, sec_submissions


def rows(*items):
    return [list(items)]  # one tag: (period end, filed, value)


def test_a_real_split_shows_in_the_restated_share_count():
    series = rows(("2022-12-31", "2023-02-01", 4.5e9), ("2022-12-31", "2024-01-31", 9.0e9))
    assert events.classify_event(series, "2023-09-20", 2.0) == "split"


def test_a_distribution_leaves_the_share_count_unchanged():
    series = rows(("2021-12-31", "2022-02-11", 1.09e9), ("2021-12-31", "2023-02-10", 1.10e9))
    assert events.classify_event(series, "2023-01-04", 1.281) == "distribution"


def test_a_small_adjustment_is_never_a_split():
    assert events.classify_event(rows(), "2019-02-26", 1.04) == "distribution"


def test_without_a_count_on_both_sides_the_event_stays_unverified():
    assert events.classify_event(rows(("2022-12-31", "2023-02-01", 4.5e9)), "2023-09-20", 2.0) == "unverified"
    assert events.classify_event([], "2023-09-20", 2.0) == "unverified"


def test_a_change_that_matches_neither_stays_unverified():
    series = rows(("2022-12-31", "2023-02-01", 1.0e9), ("2022-12-31", "2024-02-01", 1.25e9))
    assert events.classify_event(series, "2023-09-20", 1.6) == "unverified"


@pytest.mark.parametrize("ratio", [0, -2, float("nan"), float("inf"), None])
def test_an_unusable_ratio_is_unverified(ratio):
    assert events.classify_event(rows(), "2023-09-20", ratio) == "unverified"


def test_the_nearer_explanation_wins_when_both_fit():
    series = rows(("2022-12-31", "2023-02-01", 1.0e9), ("2022-12-31", "2024-02-01", 1.0e9))
    assert events.classify_event(series, "2023-09-20", 1.1) == "distribution"


def test_ge_reference_events_without_any_ticker_list():
    f = Facts(sec_facts("GE"), sec_submissions("GE"))
    got = f.classify_events([("2021-08-02", .125), ("2023-01-04", 1.281), ("2024-04-02", 1.253)])
    assert got == {"2021-08-02": "split", "2023-01-04": "distribution", "2024-04-02": "distribution"}


def test_nvo_reference_split_is_kept():
    f = Facts(sec_facts("NVO"), sec_submissions("NVO"))
    assert f.classify_events([("2023-09-20", 2.0)]) == {"2023-09-20": "split"}
    assert f.share_splits([("2023-09-20", 2.0)]) == [("2023-09-20", 2.0)]
