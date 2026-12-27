// The same cases the Python checker is tested with (tests/radar/test_contract_cases.py).

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { canonical, checkBatch, ContractError } from "../src/contract.js";

const cases = JSON.parse(readFileSync(new URL("../../../tests/radar/fixtures/contract_cases.json", import.meta.url), "utf8"));

for (const { name, ok, batch } of cases) {
  test(`radar.v1: ${name}`, () => {
    if (ok) checkBatch(batch);
    else assert.throws(() => checkBatch(batch), ContractError);
  });
}

test("canonical JSON sorts keys and keeps letters as they are", () => {
  assert.equal(canonical({ b: ["ş", null, true, 2], a: "x\n\"\u0001" }), '{"a":"x\\n\\"\\u0001","b":["ş",null,true,2]}');
});
