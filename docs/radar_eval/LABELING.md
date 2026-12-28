# Labeling guide for `extract.v3` and `v4`

Template: [labels.template.json](labels.template.json). Copy it to the data folder; **the filled file never goes to git**.
Gates and sets: [design, section 8](../RADAR_EXTRACT_V3.md#8-evaluation); what `v4` adds:
[section 7](../RADAR_EXTRACT_V4.md#7-evaluation-on-unseen-articles).

Two passes, so that the effort goes where it matters.

## Pass 1 — blind, before any answer is read

Read the article. Label only the **developments that matter**: something that moves supply, demand, inventory, cost, capacity,
rules or a company's result. Skip colour and repetition. A few lines per article.

| Field | Values |
|---|---|
| `set` | `test` (scored) or `dev` (not scored) |
| `article_kind` | `driver` `price_only` `corporate` `policy` `forecast_report` `bulletin` `other` |
| `quote` | a short passage copied from the article |
| `entities[]` | `type`, `canonical` (English; your own word if it is not a usual one), `mention` (as written) |
| `attribution` | `fact` `forecast` `allegation` `opinion` |
| `state` | `happened` `planned` `proposed` `forecast` |
| `effect` | `supply_up` `supply_down` `demand_up` `demand_down` `inventory_up` `inventory_down` `input_cost_up` `input_cost_down` `selling_price_up` `selling_price_down` `pricing_power_up` `pricing_power_down` `capex_up` `capex_down` `none` |
| `countable` | `true` only for something that **happened**, is stated as **fact** and says which way something moves |
| `direction` | when countable: `metric` and `up` / `down` |
| `event` | any short name; the same name in two articles means one development |

## Pass 2 — judge what was counted

After the run, mark **every counted signal** and every entity with evidence. One word each:

| `verdict` | When |
|---|---|
| `right` | the quote really says this, about this, as fact |
| `wrong_entity` | it is about another asset or company |
| `wrong_status` | a forecast, allegation, plan or inference counted as fact |
| `wrong_direction` | the direction is reversed, or something that only continues counted as a change |
| `wrong_scope` | right asset and direction, but of a subtype, input or derivative, another market or another period than shown |
| `not_in_quote` | the passage does not carry the claim |
| `forced_class` | the asset has no listed name and was given one |

When unsure, do not mark `right`: write `unsure` and a `note`. Unsure ones are reported apart.

`enrich-eval` prints the counted signals that have no verdict yet, and those that would count without the frozen rules. Give
`article_id`, `claim_ref` (`c1`), `entity` (its canonical name) and `verdict`.

For consumption, add one reading of the Codex usage page before and after each stage to `usage_readings` (percent used or left,
either way); `allowance_period_days` at the top of the file is 7 unless you write another.

Judging is not blind; that is why recall and links come only from pass 1.

## Do not

- do not label from the model's output in pass 1;
- do not move a dev article (the 15 of the two real runs) into the test set;
- do not paste whole article texts into the file: short quotes only.
