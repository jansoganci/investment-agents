"""radar.v1 is checked twice, here and in the ingest Worker: both must accept and refuse the same batches
(cloud/radar-ingest/test/contract.test.js reads the same file)."""

import json
from pathlib import Path

import pytest

from shared.radar import contract

CASES = json.loads((Path(__file__).parent / "fixtures" / "contract_cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_case(case):
    if case["ok"]:
        contract.check(case["batch"], 25)
    else:
        with pytest.raises(contract.ContractError):
            contract.check(case["batch"], 25)
