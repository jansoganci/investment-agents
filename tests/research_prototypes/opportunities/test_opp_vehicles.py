import pytest

from research_prototypes.opportunities.vehicles import support


@pytest.mark.parametrize("vehicle, supported, reason", [
    ({"type": "us_equity", "filer_form": "10-K", "sic": 1000}, True, "sec_filer:10-K"),
    ({"type": "us_equity", "filer_form": "20-F", "sic": 1000}, True, "sec_filer:20-F"),
    ({"type": "us_equity", "filer_form": None, "sic": 1000}, False, "no_sec_annual_report"),
    ({"type": "us_equity", "filer_form": "10-K", "sic": 4911}, False, "out_of_scope:utility"),
    ({"type": "us_equity", "filer_form": "10-K", "sic": 6022}, False, "out_of_scope:bank"),
    ({"type": "non_us_equity"}, False, "not_us_listed"),
    ({"type": "etf_equity"}, False, "not_a_company"),
    ({"type": "etf_futures"}, False, "not_a_company"),
    ({"type": "future"}, False, "not_a_company"),
    ({"type": "spot"}, False, "not_a_company"),
])
def test_what_agent_3_can_read(vehicle, supported, reason):
    assert support(vehicle) == (supported, reason)


def test_unsupported_candidates_stay_on_the_list(run, by_id):
    vehicles = {v["id"]: v for v in by_id(run())["copper-mine-halt"]["vehicles"]}
    assert vehicles["SYN.CUB"]["agent3"] and not vehicles["SYN.CUC"]["agent3"]
    assert vehicles["SYN.COPM"]["exposure"] == "equity_basket" and vehicles["SYN.CPRF"]["exposure"] == "futures"
