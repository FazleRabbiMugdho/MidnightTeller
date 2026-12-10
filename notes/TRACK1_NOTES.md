# Track 1 Notes (Rule Engine)

## Semantics Verified
- **Strict JSON types & missing facts:** `bool` is checked before `int` (`type_tag(True) == "boolean"`), so `counterparty.is_new eq 1` evaluates to `false`. `neq` and `not_in` on `MISSING` return `false`, and a surrounding `not` flips `false` to `true`.
- **`latest` aggregation:** Only the chronologically latest matching candidate is inspected (`candidates[-1]`). If that event's target field is absent or `null`, the feature returns `MISSING` without falling back to older events.
- **Facts echoed in responses:** Computed for all enabled rules in evaluation order (including rules never reached after a `stop` rule matches), excluding `event.*`, disabled rules, and `UNDEFINED:*` names.
- **Locked assumptions (A1 / A2):** Multiple matched rules combine via `SEVERITY = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}` and `REASON_POLICY = "all_matched"`. Both are single-line constants in `app/engine/runner.py`.
- **Scenario S-T05 timestamps:** Uses strictly increasing timestamps (`22:00:00` → `22:01:00` → `22:11:00` → `22:21:01` → `22:25:00`) matching `docs/BUILD_PROMPT.md` §6.3 and Problem Statement §7.2.
