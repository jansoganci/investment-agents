# Daily Radar and weekly Research

2026-12-27 · Prototype review pending. Proposed implementation and acceptance checks. No runtime changes. Keep the existing morning bulletin separate.

## 1. Review the view before changing collection

- [ ] Use a frozen news sample. From a topic count, reach every underlying post and its event. Show conflicting claims and missing evidence. Show the selected date, source, scope and data freshness on mobile and desktop.
- [ ] Check a repeated event, a multi-topic post, a forecast and a missing scan. Keep simulated failures isolated from observed data. No portfolio data, account details or raw articles in Git or public output.

## 2. Eye and operational visibility

- [ ] Audit the three scheduled scans per Istanbul day for each enabled source. Start with Emtia Defteri. Enable Dragonomi only after access and extraction tests. Disabled sources have no expected runs.
- [ ] Persist expected slot, attempt, start/end, source, last success, retries, coverage, error and publication acknowledgement. Distinguish zero new posts, partial, failed, missing and unknown. A separate heartbeat monitor must detect an offline Air. Test expired login, partial pagination, parser failure, missed slot, stale publication and recovery.
- [ ] Reconcile discovered items = existing + new + unresolved fetches, then new = complete + pending + failed. Keep rejected IDs and reason. Check source coverage separately. Retries must not inflate counts.
- [ ] Propose immediate alerts and one daily Hermes digest after the last scan (21:00 candidate), even on quiet days. Include gaps and a private Decision Desk link. Verify delivery separately. No scheduling or sending at this stage.

## 3. Daily Radar (2A)

- [ ] Keep source ID, canonical URL, post ID, publication, event, first seen and processed timestamps, versions, tags and companies including exchange/ticker when resolved. Unknown dates stay unknown. Keep original evidence private. Link posts to events and persistent topics many-to-many.
- [ ] Count distinct posts and events in code. Show day, week, month, quarter and custom ranges, comparable prior periods and incomplete coverage. A repeated story adds no confirmation. Count a post once per topic. Distinguish macro, commodity, sector, theme and company.
- [ ] Separate reported facts, claims, forecasts and interpretation. For each direction name the affected price or margin, horizon and evidence. Keep mixed or unknown cases. Compare forecasts only for compatible instruments, units and periods.
- [ ] Validate references, values, units and dates in code. A fresh model call checks the summary against source text. Missing evidence, failed checks and unavailable models cannot pass. Preserve versions, review reasons and timestamps. Source truth requires separate corroboration.
- [ ] Backfill the full historical corpus in resumable batches after cost review. Re-run twice without duplicates. Process deltas thereafter. Respect the existing monthly budget and test with isolated data.

## 4. Weekly Research (2B), later

- [ ] Group events, shortlist changes, research economic exposure, challenge independently, then track outcomes. Pilot up to five new cases per week. Revisit changed theses separately. Test novelty, materiality, duration, expectations and falsifiability without fixed weights or invented defaults.
- [ ] Support both event-to-company and company-to-market paths. Identify winners and losers, alternatives, inventory, pricing, scenarios and break conditions. Check issuer evidence and ETF holdings, roll costs and liquidity. Hand only eligible issuers to Analysis via stored records. Flag unsupported instruments explicitly.
- [ ] Replay with only information available at the cutoff. Track economics, margins and benchmark-relative results separately. No trading. Require a separate audit and owner approval before rollout.
