"""agents/analysis/figurecheck.py: the read-only look at disputed figures, on saved SEC data."""

from agents.analysis import figurecheck
from shared.sec.facts import Facts
from tests.fixtures.loader import sec_facts, sec_submissions


def test_ko_lines_show_our_net_and_debt_and_the_sec_tags():
    f = Facts(sec_facts("KO"), sec_submissions("KO"))
    text = "\n".join(figurecheck.lines_for(f, "KO"))
    assert "net we use" in text and "debt we use" in text
    assert "NetIncomeLoss:" in text
    assert "LongTermDebtNoncurrent:" in text
    assert "InterestExpense" not in text  # not a debt figure


def test_main_without_tickers_prints_the_usage(capsys):
    assert figurecheck.main([]) == 2
    assert "usage" in capsys.readouterr().out
