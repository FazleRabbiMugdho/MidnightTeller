# TESTCASES.md — Night Watch Hidden-Grader Test Suite

> **Scope:** Authoritative black-box specification test suite for **BYTE CITY | MISSION 01: NIGHT WATCH**, derived strictly from [Night_Watch_Problem_Statement.md](Night_Watch_Problem_Statement.md), [Night_Watch_Rule_Language.md](Night_Watch_Rule_Language.md), and [Night_Watch_Night_0.json](../problem_set/Night_Watch_Night_0.json).
> **Total Marks:** 100 marks across the 9 official scoring dimensions + Taka Saved tie-break.

## Wave-by-Wave Verification Gates (Run After Each Wave)

Use the table and gates below to verify progress incrementally as each wave/track completes without waiting for the other tracks.

| Wave / Branch | Owner | What Is Running | Test Cases That MUST Pass Right After This Wave |
|---|---|---|---|
| **Wave 0** (`main`) | M3 | FastAPI + Contracts + `MockGateway` + `MockRuleEngine` + `MockRuleCompiler` | `W0-1` (`/health`), `W0-2` (Keyword assertions `36+8+49=93`), `W0-3` (Full Night 0 `S-014` byte-exact replay), `W0-4` (`400 MALFORMED_JSON` in §8 `T8-1a`), `W0-5` (`/debug/*` admin guard `404`/`401`/`200`), `W0-6` (Render public HTTPS `/health`) |
| **Wave 1 · Track 1** (`track1-engine`) | M1 | `RealRuleEngine` (Facts, 49 Features, Evaluator, Runner) + `tools/replay.py` | **§1 (`S-F01`, `S-F02`, `S-F03`)** & **§2 Evaluator (`S-E01`)** offline/via `POST /debug/engine/evaluate`; Night 0 + `S-T01`, `S-T02`, `S-T05` engine checks (`test_scenarios_offline.py`); `replay.py` against Wave 0 mock (`Night 0` = 100%) |
| **Wave 1 · Track 2** (`track2-compiler`) | M2 | `RealRuleCompiler` + `MemoryRuleCache` + `NullJournal` + Validators + `tools/compile_eval.py` | **§2 Compiler (`S-E01` rule texts, `S-E02` 422/A5 fallback)** + ALL spoken rule texts from `S-F01..S-F03`, `S-C01`, `S-O01`, `S-V01`, `S-L01`, `S-I01`, `S-ISO-*` via `POST /debug/compiler/compile`; `compile_eval.py --live` (`>= 19/20`); softened age-band & window-phrasing checks |
| **Wave 1 · Track 3** (`track3-gateway`) | M3 | `RealGateway` (Validation, Ledger, Sequencer, 7-step Pipeline) + `tools/load_test.py` | **Night 0 (`S-014`)** via `RealGateway` + mocks; **§3 (`S-C01`)**, **§4 (`S-O01`)**, **§5 (`S-V01`)**, **§6 (`S-L01`)**, **§7 (`S-I01`)**, **§8 (`S-VLD01`)**, **§9 (`S-ISO-A/B/C`)** (with stubbed rule bodies); idle-only eviction (ended sessions NOT evicted); `tools/load_test.py` (5 nights x 30 burst) |
| **Wave 2** (`main`) | All | Full wired system (`RealRuleEngine` + `RealRuleCompiler` + `RealGateway`, zero mocks) | **ALL Sections §1–§9 (`S-F01..S-F03`, `S-E01..S-E02`, `S-C01`, `S-O01`, `S-V01`, `S-L01`, `S-I01`, `S-VLD01`, `S-ISO-A/B/C`) + Night 0 + `S-T01..S-T05`** locally AND on live HTTPS Render URL |

---

### Gate 0 — Wave 0 Verification (`main`, Run Right Now!)

Run these 6 checks as soon as Wave 0 is built (`uv run uvicorn app.main:app --port 8000 --workers 1`):

1. **`W0-1` Health & Cold Readiness:**
   - `GET /health` -> `200` `{"status":"ok"}` (instant, no DB/LLM calls).
2. **`W0-2` Keyword Registry Counts:**
   - `uv run python -c "import app.contracts.keywords as k; print(len(k.KEYWORDS))"` -> exits `0`, prints `93` (`36` event + `8` builtin + `49` feature).
3. **`W0-3` Night 0 (`S-014`) Byte-Exact Fixture Replay:**
   - Replay all 7 deliveries of [Night_Watch_Night_0.json](../problem_set/Night_Watch_Night_0.json) sequentially to `POST /decide` (`seq 1..7`, preserving `[4, 3]` delivery order in file) -> every status (`200`) and JSON body matches `fixtures/night0.json` verbatim (including `seq 6` `HOLD`, `balance_after: 65000`, `facts`, and `explanation`).
4. **`W0-4` Raw-Body Malformed JSON Check (from §8 `T8-1a`):**
   - `POST /decide` with raw body `[1, 2]` -> `400` `{"error":"MALFORMED_JSON"}` (must NOT return FastAPI's `422`!).
   - `POST /decide` with raw body `{not json` -> `400` `{"error":"MALFORMED_JSON"}`.
   - `POST /decide` with empty body `""` -> `400` `{"error":"MALFORMED_JSON"}`.
5. **`W0-5` Admin Guard on `/debug/*`:**
   - When `ADMIN_TOKEN` is unset: `GET /debug/engine/ping` -> `404`.
   - When `ADMIN_TOKEN=secret`: without header or wrong `X-Admin-Token` -> `401`; with `X-Admin-Token: secret` -> `200` (`{"track":1,"impl":"mock"}`, `{"track":2,"impl":"mock"}`, `{"track":3,"impl":"mock"}`).
6. **`W0-6` Live HTTPS Render + Hygiene Gate:**
   - `GET https://<your-render-url>/health` -> `200` `{"status":"ok"}`.
   - GitHub repo is **private** (stays private until 10:00 PM BST); `README.md` has the **AI Coding Assistants Used** section; `.env` is ignored and zero secrets exist in git; branches `track1-engine`, `track2-compiler`, `track3-gateway` are pushed.

---

### Gate 1 — Wave 1 Track Gates (Parallel Verification)

- **Track 1 (`track1-engine`) Gate:**
  1. `uv run pytest tests/track1 -q` passes (all 8 built-ins + all 49 features covered).
  2. Feed compiled rule ASTs + event/history from **§1 (`S-F01` `seq 4, 6`; `S-F02` `seq 2, 3, 4`; `S-F03` `seq 2, 3`)** and **§2 (`S-E01` `seq 2, 3`)** to `RealRuleEngine` / `POST /debug/engine/evaluate` -> exact `decision`, `matched_rules`, `reason_codes`, `freeze`, and `facts` match.
  3. `uv run python tools/replay.py --base-url http://localhost:8000 --night fixtures/night0.json` exits `0` (100% checks passed).

- **Track 2 (`track2-compiler`) Gate:**
  1. `uv run pytest tests/track2 -q` passes (0 external calls in unit suite).
  2. `uv run python tools/compile_eval.py` scores `20/20` offline; `uv run python tools/compile_eval.py --live` scores `>= 19/20` (`20/20` target) with p95 `< 5500 ms`.
  3. Compile every rule text from **§1–§9 (`S-F01..S-F03`, `S-E01`, `S-C01`, `S-O01`, `S-V01`, `S-L01`, `S-I01`, `S-ISO-*`)** via `POST /debug/compiler/compile` -> exact `when` / `then` / `stop` match, zero false `422`s on age bands (`18-25`..`60+`) or feature-window phrasing, and `S-E02` fault-injected failure returns `422` / uses A5 fallback cleanly.

- **Track 3 (`track3-gateway`) Gate:**
  1. `uv run pytest tests/track3 -q` passes, including Night 0 through `RealGateway` + mocks and the **ended-session non-eviction test** (`ended == True` is NOT evicted until idle `> 7200s`).
  2. Run **§3 (`S-C01`)**, **§4 (`S-O01`)**, **§5 (`S-V01`)**, **§6 (`S-L01`)**, **§7 (`S-I01`)**, **§8 (`S-VLD01`)**, and **§9 (`S-ISO-A/B/C`)** against `RealGateway` (with stubbed rule bodies in place of LLM) -> 100% exact HTTP status, `error`, `decision`, `reason_codes`, `actions`, and `balance_after`.
  3. `uv run python tools/load_test.py --base-url http://localhost:8000 --nights 5` passes with 0 `5xx`, 0 negative balances, and p95 `< 1500 ms`.

---

### Gate 2 — Wave 2 Full Integration Gate (`main` Local & Live Render HTTPS)

1. `uv run pytest -q` (both offline and `--live` Night 0 test) is 100% green.
2. Execute **every night in Sections 1–9 (`S-F01` through `S-ISO-C`)** plus `Night 0` and `S-T01..S-T05` (`uv run python tools/replay.py --base-url https://<your-render-url> --all --session-suffix PROD1`) -> **100/100 dimension checks pass**, exit code `0`.
3. `uv run python tools/load_test.py --base-url https://<your-render-url> --nights 5` passes against production HTTPS.
4. `README.md` lists every AI coding assistant used; submit form **before 10:00 PM BST**; switch GitHub repo from **private -> public between 10:00–10:05 PM BST**.

---

> **Multi-rule note:** Where a test triggers multiple enabled rules without `stop: true`, expected `decision` follows strict severity (`DECLINE > HOLD > APPROVE`) and `reason_codes` collects matched non-`NONE` reasons in evaluation order (de-duplicated, falling back to `["NONE"]` if empty).

---

## 1. Facts & Features (18 marks)

### Trap Coverage
- **1.1** `facts` includes EVERY built-in fact and `f.*` feature read by **any enabled rule** in the live ruleset (even rules not reached due to `stop: true`), with `null` when missing; excludes `event.*`, disabled rules' facts, and undefined keywords.
- **1.2** Window `[t - W, t]` is inclusive at both ends using `ts` (never `received_at`); `mins_since_*` uses whole-minute floor rounding.
- **1.3** All 6 `include_current = true` features (`f.agents_90m`, `f.card_max_120m`, `f.cp_senders_30m`, `f.out_sum_30m_inc`, `f.senders_15m`, `f.senders_to_cp_60m`) vs `include_current = false` twins (`f.out_sum_30m`, `f.card_max_30m`, `f.payers_60m`), plus missing-key -> `null` (not `0`).
- **1.4** Built-in edge cases: `txn.amount_pct_of_monthly_avg` with `avg_monthly_out == 0`, `txn.hour` & Dhaka calendar `counterparty.first_seen_days` across UTC midnight (`00:30+06:00`), `txn.geo_is_home` missing on events without `geo`, and `f.*` seeing pre-`RULES_UPDATE` history.
- **1.5** Undefined keywords/windows (external risk score, `out_count_45m`) evaluate as missing (`false` leaf, never computed).

### Night `S-F01` `[Wave 1: T1 Engine + T2 Compiler | Wave 2: E2E]` — `facts` Echo Scope, `ts` vs `received_at`, Floor Minutes, Pre-`RULES_UPDATE` History & Undefined Features

**Delivery order:** Sequential (`seq` 1..6).

#### `seq 1` — `SESSION_START`
```json
{
  "session_id": "S-F01",
  "seq": 1,
  "type": "SESSION_START",
  "ts": "2026-12-10T22:00:00+06:00",
  "received_at": "2026-12-10T22:00:00+06:00",
  "config": {
    "night_start": "2026-12-10T22:00:00+06:00",
    "night_end": "2026-12-11T04:00:00+06:00",
    "hold_capacity_per_hour": 5,
    "gap_timeout_ms": 1500,
    "accounts": [
      { "account_id": "A-1", "customer_id": "C-1", "balance": 100000 }
    ],
    "rules": {
      "version": "R-F1",
      "default": { "decision": "APPROVE", "reason": "NONE" },
      "rules": [
        {
          "id": "R-DIS",
          "priority": 5,
          "enabled": false,
          "text": "If the hour a clock in Dhaka showed when the event happened is 22 or more, then decline it as card testing, and don't check any further rules."
        },
        {
          "id": "R-UNDEF",
          "priority": 10,
          "enabled": true,
          "text": "If either the customer's external risk score is 50 or more or the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 45 minutes before this one is 1 or more, then decline it as an account takeover, and don't check any further rules."
        },
        {
          "id": "R-STOP",
          "priority": 20,
          "enabled": true,
          "text": "If both the transaction amount is 5000 Taka or more and the customer's latest SIM swap was 60 minutes ago or less, then hold it for the analysts as an account takeover, and don't check any further rules."
        },
        {
          "id": "R-UNREACHED",
          "priority": 30,
          "enabled": true,
          "text": "If both the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 10 minutes before this one is at least 1 and the largest amount among earlier transfers of the same account in the 60 minutes before this one is 1000 Taka or more, then decline it as mule activity, and don't check any further rules."
        }
      ]
    }
  }
}
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

#### `seq 2` — `LOGIN` (failed, pre-`RULES_UPDATE` history)
```json
{
  "session_id": "S-F01",
  "seq": 2,
  "type": "LOGIN",
  "ts": "2026-12-10T22:04:00+06:00",
  "received_at": "2026-12-10T22:04:02+06:00",
  "customer": {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 500,
    "last_active_days": 1,
    "avg_monthly_out": 20000,
    "home_geo": "Dhaka"
  },
  "device_id": "D-1",
  "geo": "Dhaka",
  "success": false
}
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

#### `seq 3` — `SIM_SWAP` (huge `received_at` delay trap)
```json
{
  "session_id": "S-F01",
  "seq": 3,
  "type": "SIM_SWAP",
  "ts": "2026-12-10T22:05:00+06:00",
  "received_at": "2026-12-10T22:19:50+06:00",
  "customer": {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 500,
    "last_active_days": 1,
    "avg_monthly_out": 20000,
    "home_geo": "Dhaka"
  }
}
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

#### `seq 4` — `BILL_PAY` (tests floor rounding `10m59s -> 10`, `ts` vs `received_at`, disabled/undefined exclusion, unreached `null` fact)
```json
{
  "session_id": "S-F01",
  "seq": 4,
  "type": "BILL_PAY",
  "ts": "2026-12-10T22:15:59+06:00",
  "received_at": "2026-12-10T22:19:55+06:00",
  "customer": {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 500,
    "last_active_days": 1,
    "avg_monthly_out": 20000,
    "home_geo": "Dhaka"
  },
  "account_id": "A-1",
  "amount": 5000,
  "biller_category": "GAS"
}
```
- **Expected:** `200`
```json
{
  "decision": "HOLD",
  "reason_codes": ["ACCOUNT_TAKEOVER"],
  "matched_rules": ["R-STOP"],
  "actions": [],
  "balance_after": 95000,
  "facts": {
    "f.mins_since_sim_swap": 10,
    "f.out_count_10m": 0,
    "f.tr_max_60m": null
  },
  "explanation": "HOLD by R-STOP (ACCOUNT_TAKEOVER); facts: f.mins_since_sim_swap=10, f.out_count_10m=0, f.tr_max_60m=null."
}
```
*(Checks: `txn.hour` omitted because `R-DIS` is disabled; `event.amount` omitted; undefined risk score and 45m window omitted and `R-UNDEF` false; `f.mins_since_sim_swap` uses `ts` `22:05:00 -> 22:15:59` = `floor(10m59s) = 10`; `f.out_count_10m` and `f.tr_max_60m` echoed even though `R-STOP` stopped before `R-UNREACHED`.)*

#### `seq 5` — `RULES_UPDATE` (adds `R-LOG` reading `f.failed_25m`)
```json
{
  "session_id": "S-F01",
  "seq": 5,
  "type": "RULES_UPDATE",
  "ts": "2026-12-10T22:20:00+06:00",
  "received_at": "2026-12-10T22:20:00+06:00",
  "rules": {
    "version": "R-F2",
    "default": { "decision": "APPROVE", "reason": "NONE" },
    "rules": [
      {
        "id": "R-STOP",
        "priority": 20,
        "enabled": true,
        "text": "If both the transaction amount is 5000 Taka or more and the customer's latest SIM swap was 60 minutes ago or less, then hold it for the analysts as an account takeover, and don't check any further rules."
      },
      {
        "id": "R-LOG",
        "priority": 25,
        "enabled": true,
        "text": "If the customer has failed to log in 1 or more times in the 25 minutes before this event, then hold it for the analysts as an account takeover, and keep checking the rest."
      },
      {
        "id": "R-UNREACHED",
        "priority": 30,
        "enabled": true,
        "text": "If both the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 10 minutes before this one is at least 1 and the largest amount among earlier transfers of the same account in the 60 minutes before this one is 1000 Taka or more, then decline it as mule activity, and don't check any further rules."
      }
    ]
  }
}
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

#### `seq 6` — `TRANSFER` (exact lower boundary `[t-10m, t]` + pre-`RULES_UPDATE` login)
```json
{
  "session_id": "S-F01",
  "seq": 6,
  "type": "TRANSFER",
  "ts": "2026-12-10T22:25:59+06:00",
  "received_at": "2026-12-10T22:26:01+06:00",
  "customer": {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 500,
    "last_active_days": 1,
    "avg_monthly_out": 20000,
    "home_geo": "Dhaka"
  },
  "account_id": "A-1",
  "amount": 6000,
  "rail": "NPSB",
  "device_id": "D-1",
  "geo": "Dhaka",
  "counterparty": {
    "account_id": "X-1",
    "bank": "BRAC Bank",
    "name": "Payee One",
    "first_seen": null
  },
  "memo": null
}
```
- **Expected:** `200`
```json
{
  "decision": "HOLD",
  "reason_codes": ["ACCOUNT_TAKEOVER"],
  "matched_rules": ["R-STOP"],
  "actions": [],
  "balance_after": 89000,
  "facts": {
    "f.mins_since_sim_swap": 20,
    "f.failed_25m": 1,
    "f.out_count_10m": 1,
    "f.tr_max_60m": null
  },
  "explanation": "HOLD by R-STOP (ACCOUNT_TAKEOVER); facts: f.mins_since_sim_swap=20, f.failed_25m=1, f.out_count_10m=1, f.tr_max_60m=null."
}
```
*(Checks: `seq 2` failed login at `22:04:00` is inside `[22:00:59, 22:25:59]` and visible after `RULES_UPDATE`; `seq 4` `BILL_PAY` at `22:15:59` lies on the exact inclusive start `t - 10m = 22:15:59` -> `f.out_count_10m = 1`, while `f.tr_max_60m` remains `null` because `BILL_PAY` is not `TRANSFER`.)*

---

### Night `S-F02` `[Wave 1: T1 Engine + T2 Compiler | Wave 2: E2E]` — All 6 `include_current = true` Features vs `include_current = false` Twins + Missing Key -> `null`

**Delivery order:** Sequential (`seq` 1..5).

#### `seq 1` — `SESSION_START`
```json
{
  "session_id": "S-F02",
  "seq": 1,
  "type": "SESSION_START",
  "ts": "2026-12-10T22:00:00+06:00",
  "received_at": "2026-12-10T22:00:00+06:00",
  "config": {
    "night_start": "2026-12-10T22:00:00+06:00",
    "night_end": "2026-12-11T04:00:00+06:00",
    "hold_capacity_per_hour": 5,
    "gap_timeout_ms": 1500,
    "accounts": [
      { "account_id": "A-1", "customer_id": "C-1", "balance": 50000 }
    ],
    "rules": {
      "version": "R-INC",
      "default": { "decision": "APPROVE", "reason": "NONE" },
      "rules": [
        {
          "id": "R-INC-1",
          "priority": 10,
          "enabled": true,
          "text": "If all of these: the number of different MFS agents among MFS cash-outs of the same account in the 90 minutes before this event, including this one, is at least 2, the largest amount among card payments of the same card in the 120 minutes before this event, including this one, is at least 5000, the largest amount among earlier card payments of the same card in the 30 minutes before this event is at least 5000, the sum of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 30 minutes before this one, including this one, is at least 999999, and the sum of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 30 minutes before this one is at least 999999, then hold it for the analysts as mule activity, and keep checking the rest."
        },
        {
          "id": "R-INC-2",
          "priority": 20,
          "enabled": true,
          "text": "If all of these: the number of different sending accounts among transfers to the same payee account in the 30 minutes before this event, including this one, is at least 2, the number of different sending accounts among transfers to the same payee account in the 15 minutes before this event, including this one, is at least 2, the number of different sending accounts among transfers to the same payee account in the 60 minutes before this event, including this one, is at least 2, and the number of different sending accounts among earlier transfers to the same payee account in the 60 minutes before this event is at least 2, then decline it as mule activity, and don't check any further rules."
        }
      ]
    }
  }
}
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

#### `seq 2` — `MFS_CASHOUT` (`agent_id: "AG-1"`, `amount: 1000`)
```json
{
  "session_id": "S-F02",
  "seq": 2,
  "type": "MFS_CASHOUT",
  "ts": "2026-12-10T22:05:00+06:00",
  "received_at": "2026-12-10T22:05:00+06:00",
  "customer": {
    "id": "C-1",
    "segment": "GENERAL",
    "age_band": "36-45",
    "account_age_days": 400,
    "last_active_days": 2,
    "avg_monthly_out": 15000,
    "home_geo": "Dhaka"
  },
  "account_id": "A-1",
  "amount": 1000,
  "agent_id": "AG-1",
  "geo": "Dhaka"
}
```
- **Expected:** `200`
```json
{
  "decision": "APPROVE",
  "reason_codes": ["NONE"],
  "matched_rules": [],
  "actions": [],
  "balance_after": 49000,
  "facts": {
    "f.agents_90m": 1,
    "f.card_max_120m": null,
    "f.card_max_30m": null,
    "f.out_sum_30m_inc": 1000,
    "f.out_sum_30m": 0,
    "f.cp_senders_30m": null,
    "f.senders_15m": null,
    "f.senders_to_cp_60m": null,
    "f.payers_60m": null
  },
  "explanation": "APPROVE by default of ruleset R-INC (NONE); ..."
}
```
*(Notice: `f.agents_90m = 1` and `f.out_sum_30m_inc = 1000` include current; `f.out_sum_30m = 0` excludes current; `f.cp_senders_30m`, `f.senders_15m`, `f.senders_to_cp_60m`, `f.payers_60m`, `f.card_max_*` are `null` because `MFS_CASHOUT` has no `counterparty.account_id` or `card_id` key!)*

#### `seq 3` — `CARD_TXN` (`card_id: "CARD-1"`, `amount: 2500`)
```json
{
  "session_id": "S-F02",
  "seq": 3,
  "type": "CARD_TXN",
  "ts": "2026-12-10T22:10:00+06:00",
  "received_at": "2026-12-10T22:10:00+06:00",
  "customer": {
    "id": "C-1",
    "segment": "GENERAL",
    "age_band": "36-45",
    "account_age_days": 400,
    "last_active_days": 2,
    "avg_monthly_out": 15000,
    "home_geo": "Dhaka"
  },
  "account_id": "A-1",
  "amount": 2500,
  "card_id": "CARD-1",
  "merchant": { "id": "M-1", "category": "GROCERY", "country": "BD" },
  "entry_mode": "POS"
}
```
- **Expected:** `200`
```json
{
  "decision": "APPROVE",
  "reason_codes": ["NONE"],
  "matched_rules": [],
  "actions": [],
  "balance_after": 46500,
  "facts": {
    "f.agents_90m": 1,
    "f.card_max_120m": 2500,
    "f.card_max_30m": null,
    "f.out_sum_30m_inc": 3500,
    "f.out_sum_30m": 1000,
    "f.cp_senders_30m": null,
    "f.senders_15m": null,
    "f.senders_to_cp_60m": null,
    "f.payers_60m": null
  },
  "explanation": "..."
}
```

#### `seq 4` — `TRANSFER` (`A-1` -> `X-MULE`, `amount: 4000`)
```json
{
  "session_id": "S-F02",
  "seq": 4,
  "type": "TRANSFER",
  "ts": "2026-12-10T22:15:00+06:00",
  "received_at": "2026-12-10T22:15:00+06:00",
  "customer": {
    "id": "C-1",
    "segment": "GENERAL",
    "age_band": "36-45",
    "account_age_days": 400,
    "last_active_days": 2,
    "avg_monthly_out": 15000,
    "home_geo": "Dhaka"
  },
  "account_id": "A-1",
  "amount": 4000,
  "rail": "NPSB",
  "device_id": "D-1",
  "geo": "Dhaka",
  "counterparty": {
    "account_id": "X-MULE",
    "bank": "City Bank",
    "name": "Mule",
    "first_seen": null
  }
}
```
- **Expected:** `200`
```json
{
  "decision": "APPROVE",
  "reason_codes": ["NONE"],
  "matched_rules": [],
  "actions": [],
  "balance_after": 42500,
  "facts": {
    "f.agents_90m": 1,
    "f.card_max_120m": null,
    "f.card_max_30m": null,
    "f.out_sum_30m_inc": 7500,
    "f.out_sum_30m": 3500,
    "f.cp_senders_30m": 1,
    "f.senders_15m": 1,
    "f.senders_to_cp_60m": 1,
    "f.payers_60m": 0
  },
  "explanation": "..."
}
```

#### `seq 5` — `SESSION_END`
```json
{ "session_id": "S-F02", "seq": 5, "type": "SESSION_END", "ts": "2026-12-10T22:20:00+06:00", "received_at": "2026-12-10T22:20:00+06:00" }
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

---

### Night `S-F03` `[Wave 1: T1 Engine + T2 Compiler | Wave 2: E2E]` — Built-In Facts Across Midnight (`+06:00`), `avg_monthly_out == 0`, and `txn.geo_is_home`

**Delivery order:** Sequential (`seq` 1..4).

#### `seq 1` — `SESSION_START`
```json
{
  "session_id": "S-F03",
  "seq": 1,
  "type": "SESSION_START",
  "ts": "2026-12-10T23:50:00+06:00",
  "received_at": "2026-12-10T23:50:00+06:00",
  "config": {
    "night_start": "2026-12-10T23:50:00+06:00",
    "night_end": "2026-12-11T04:00:00+06:00",
    "hold_capacity_per_hour": 5,
    "gap_timeout_ms": 1500,
    "accounts": [
      { "account_id": "A-1", "customer_id": "C-1", "balance": 20000 }
    ],
    "rules": {
      "version": "R-BI",
      "default": { "decision": "APPROVE", "reason": "NONE" },
      "rules": [
        {
          "id": "R-BI-1",
          "priority": 10,
          "enabled": true,
          "text": "If all of these: the hour a clock in Dhaka showed when the event happened is 0, the amount as a percentage of the customer's average monthly outgoing amount is at least 50000, how many days ago the customer first paid this payee is 1, and whether the event was made in the customer's home city is equal to true, then hold it for the analysts as a dormant reactivation, and don't check any further rules."
        }
      ]
    }
  }
}
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

#### `seq 2` — `BILL_PAY` (`2026-12-11T00:30:00+06:00` = `2026-12-10T18:30:00Z` UTC!)
```json
{
  "session_id": "S-F03",
  "seq": 2,
  "type": "BILL_PAY",
  "ts": "2026-12-11T00:30:00+06:00",
  "received_at": "2026-12-11T00:30:00+06:00",
  "customer": {
    "id": "C-1",
    "segment": "STUDENT",
    "age_band": "18-25",
    "account_age_days": 100,
    "last_active_days": 90,
    "avg_monthly_out": 0,
    "home_geo": "Rajshahi"
  },
  "account_id": "A-1",
  "amount": 500,
  "biller_category": "ELECTRICITY"
}
```
- **Expected:** `200`
```json
{
  "decision": "APPROVE",
  "reason_codes": ["NONE"],
  "matched_rules": [],
  "actions": [],
  "balance_after": 19500,
  "facts": {
    "txn.hour": 0,
    "txn.amount_pct_of_monthly_avg": 50000,
    "counterparty.first_seen_days": null,
    "txn.geo_is_home": null
  },
  "explanation": "..."
}
```
*(Checks: `txn.hour == 0` in Dhaka, NOT `18` UTC; `avg_monthly_out = 0` -> `floor(500 * 100 / max(1, 0)) = 50000`; `BILL_PAY` has no `geo` -> `txn.geo_is_home = null`, and is not `TRANSFER` -> `counterparty.first_seen_days = null`.)*

#### `seq 3` — `TRANSFER` (`ts = 2026-12-11T00:35:00+06:00`, `first_seen = "2026-12-10"`)
```json
{
  "session_id": "S-F03",
  "seq": 3,
  "type": "TRANSFER",
  "ts": "2026-12-11T00:35:00+06:00",
  "received_at": "2026-12-11T00:35:00+06:00",
  "customer": {
    "id": "C-1",
    "segment": "STUDENT",
    "age_band": "18-25",
    "account_age_days": 100,
    "last_active_days": 90,
    "avg_monthly_out": 0,
    "home_geo": "Rajshahi"
  },
  "account_id": "A-1",
  "amount": 500,
  "rail": "NPSB",
  "device_id": "D-1",
  "geo": "Rajshahi",
  "counterparty": {
    "account_id": "X-2",
    "bank": "Pubali Bank",
    "name": "Friend",
    "first_seen": "2026-12-10"
  }
}
```
- **Expected:** `200`
```json
{
  "decision": "HOLD",
  "reason_codes": ["DORMANT_REACTIVATION"],
  "matched_rules": ["R-BI-1"],
  "actions": [],
  "balance_after": 19000,
  "facts": {
    "txn.hour": 0,
    "txn.amount_pct_of_monthly_avg": 50000,
    "counterparty.first_seen_days": 1,
    "txn.geo_is_home": true
  },
  "explanation": "..."
}
```
*(Dhaka calendar date `2026-12-11` - `2026-12-10` = `1` day; `geo` `"Rajshahi"` == `home_geo` `"Rajshahi"` -> `true`.)*

#### `seq 4` — `SESSION_END`
```json
{ "session_id": "S-F03", "seq": 4, "type": "SESSION_END", "ts": "2026-12-11T00:40:00+06:00", "received_at": "2026-12-11T00:40:00+06:00" }
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

---

## 2. Rule Engine & Natural-Language Compilation (14 marks)

### Trap Coverage
- **2.1** Outcome-first vs outcome-last phrasing, nested `all`/`any`/`not` up to 5 levels, empty `all` = `true`, empty `any` = `false`.
- **2.2** Strict JSON typing (`bool != int`, `int != str`), `neq`/`not_in` on missing/wrong-type facts -> `false`, flipped to `true` by outer `not`.
- **2.3** `contains_any` with Unicode NFC normalization (`cafe\u0301` vs `"café"`), case-insensitivity, Bangla/Banglish/English memos, and `""` empty string element matching present `""` memo vs `null`.
- **2.4** Priority ordering (ascending), tie-breaking by `id` in ascending code-point order (`"R-10" < "R-2"`), `enabled: false`, `stop: true` vs `stop: false`.
- **2.5** `RULES_UPDATE` full mid-night replacement + `422 COMPILATION_FAILED` taking its `seq` turn, keeping previous ruleset (or using `default` after failed `SESSION_START`).

### Night `S-E01` `[Wave 1: T1 Engine + T2 Compiler | Wave 2: E2E]` — Strict Types, Missing/`not`, Depth-5 Nesting, NFC Bangla/Banglish `contains_any`, Tie-Break & `stop`

**Delivery order:** Sequential (`seq` 1..4).

#### `seq 1` — `SESSION_START`
```json
{
  "session_id": "S-E01",
  "seq": 1,
  "type": "SESSION_START",
  "ts": "2026-12-10T22:00:00+06:00",
  "received_at": "2026-12-10T22:00:00+06:00",
  "config": {
    "night_start": "2026-12-10T22:00:00+06:00",
    "night_end": "2026-12-11T04:00:00+06:00",
    "hold_capacity_per_hour": 5,
    "gap_timeout_ms": 1500,
    "accounts": [
      { "account_id": "A-1", "customer_id": "C-1", "balance": 100000 }
    ],
    "rules": {
      "version": "R-ENG-1",
      "default": { "decision": "APPROVE", "reason": "NONE" },
      "rules": [
        {
          "id": "R-TYPE",
          "priority": 5,
          "enabled": true,
          "text": "Decline it as card testing and don't check any further rules if either whether the payee is new equals the number 1 or the transaction amount equals the string \"7000\"."
        },
        {
          "id": "R-2",
          "priority": 10,
          "enabled": true,
          "text": "If both all of an empty list of conditions are met, which is always true, and it is not the case that either what the merchant sells is not equal to \"GROCERY\" or the merchant's country is none of these: \"BD\", then hold it for the analysts as a dormant reactivation, and keep checking the rest."
        },
        {
          "id": "R-10",
          "priority": 10,
          "enabled": true,
          "text": "If all of these: the memo contains any of these, ignoring case: \"café\", \"জরুরি\", \"bkash\", it is not the case that the transfer rail is one of an empty list of values, which is never true, and either the memo contains any of these, ignoring case: \"\" or the transaction amount is less than 0, then decline it as a social engineering scam, and don't check any further rules."
        },
        {
          "id": "R-AFTER-STOP",
          "priority": 20,
          "enabled": true,
          "text": "If the transaction amount is at least 1 Taka, then approve it with no fraud reason, and keep checking the rest."
        }
      ]
    }
  }
}
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

#### `seq 2` — `TRANSFER` (`amount: 7000`, `first_seen: null`, `memo: "urgent cafe\u0301 ফি"`)
```json
{
  "session_id": "S-E01",
  "seq": 2,
  "type": "TRANSFER",
  "ts": "2026-12-10T22:05:00+06:00",
  "received_at": "2026-12-10T22:05:00+06:00",
  "customer": {
    "id": "C-1",
    "segment": "ELDERLY",
    "age_band": "60+",
    "account_age_days": 1000,
    "last_active_days": 5,
    "avg_monthly_out": 10000,
    "home_geo": "Dhaka"
  },
  "account_id": "A-1",
  "amount": 7000,
  "rail": "NPSB",
  "device_id": "D-1",
  "geo": "Dhaka",
  "counterparty": {
    "account_id": "X-1",
    "bank": "DBBL",
    "name": "Caller",
    "first_seen": null
  },
  "memo": "urgent cafe\u0301 ফি"
}
```
- **Expected:** `200`
```json
{
  "decision": "DECLINE",
  "reason_codes": ["SOCIAL_ENGINEERING_SCAM"],
  "matched_rules": ["R-10"],
  "actions": [],
  "balance_after": 100000,
  "facts": {
    "counterparty.is_new": true
  },
  "explanation": "..."
}
```
*(Checks: `R-TYPE` does not match because `true != 1` and `7000 != "7000"`. At priority `10`, `"R-10" < "R-2"` in ascending code-point order, so `R-10` runs first, matches via NFC `"café"` == `"cafe\u0301"`, `not(in []) == true`, and `contains_any [""]` on present string, and stops before `R-2`.)*

#### `seq 3` — `TRANSFER` (`memo: ""`, missing `"café"`/`"জরুরি"`/`"bkash"` so `R-10` fails, `R-2` runs & matches, `R-AFTER-STOP` runs)
```json
{
  "session_id": "S-E01",
  "seq": 3,
  "type": "TRANSFER",
  "ts": "2026-12-10T22:10:00+06:00",
  "received_at": "2026-12-10T22:10:00+06:00",
  "customer": {
    "id": "C-1",
    "segment": "ELDERLY",
    "age_band": "60+",
    "account_age_days": 1000,
    "last_active_days": 5,
    "avg_monthly_out": 10000,
    "home_geo": "Dhaka"
  },
  "account_id": "A-1",
  "amount": 7000,
  "rail": "NPSB",
  "device_id": "D-1",
  "geo": "Dhaka",
  "counterparty": {
    "account_id": "X-1",
    "bank": "DBBL",
    "name": "Caller",
    "first_seen": null
  },
  "memo": ""
}
```
- **Expected:** `200`
```json
{
  "decision": "HOLD",
  "reason_codes": ["DORMANT_REACTIVATION"],
  "matched_rules": ["R-2", "R-AFTER-STOP"],
  "actions": [],
  "balance_after": 93000,
  "facts": {
    "counterparty.is_new": true
  },
  "explanation": "..."
}
```
*(Checks: `R-10` did not match so its `stop: true` did not fire; `R-2` matched with `not(any([neq_on_missing=false, not_in_on_missing=false])) = true`, `stop: false`; `R-AFTER-STOP` matched `APPROVE NONE`; combined decision `HOLD > APPROVE` -> `HOLD ["DORMANT_REACTIVATION"]`.)*

#### `seq 4` — `SESSION_END`
```json
{ "session_id": "S-E01", "seq": 4, "type": "SESSION_END", "ts": "2026-12-10T22:15:00+06:00", "received_at": "2026-12-10T22:15:00+06:00" }
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

---

### Night `S-E02` `[Wave 1: T2 Compiler + T3 Gateway | Wave 2: E2E]` — `RULES_UPDATE` Full Replacement & `422 COMPILATION_FAILED` Behavior (Reference Rule)

> **Note on `422`:** Per Rule Language §1.8, `422 COMPILATION_FAILED` is never the *correct* grader answer for valid §1.7 rules, but the grader/test-runner tests your service's `422` handling when compilation fails (e.g., via fault injection or intentionally uncompilable rule text). Below specifies exact state transitions if compilation fails on `SESSION_START` or `RULES_UPDATE`.

- **Case A (Failed `SESSION_START` `seq 1`, `default: {"decision":"HOLD","reason":"NONE"}`):**
  1. `seq 1` `SESSION_START` fails compilation -> `422 {"error":"COMPILATION_FAILED"}` (consumes `seq 1`).
  2. Duplicate `seq 1` -> `422 {"error":"COMPILATION_FAILED"}`.
  3. `seq 2` `TRANSFER` (`amount: 1000`) -> evaluates empty ruleset -> uses `default` -> `200 {"decision":"HOLD","reason_codes":["NONE"],"matched_rules":[],"actions":[],"balance_after":..., "facts":{}}`.
- **Case B (Valid `SESSION_START` `R-1`, then failed `RULES_UPDATE` `seq 2`, then valid `RULES_UPDATE` `seq 3`):**
  1. `seq 1` `SESSION_START` (`R-1`: `amount >= 1000 -> HOLD`) -> `200 ACK`.
  2. `seq 2` `RULES_UPDATE` fails compilation -> `422 {"error":"COMPILATION_FAILED"}` (consumes `seq 2`).
  3. Duplicate `seq 2` -> `422 {"error":"COMPILATION_FAILED"}`.
  4. `seq 3` `TRANSFER` (`amount: 1000`) -> `R-1` STILL in force -> `200 HOLD`.
  5. `seq 4` `RULES_UPDATE` (`R-2`: `rules: []`, `default: APPROVE`) -> `200 ACK` (complete replacement drops `R-1`!).
  6. `seq 5` `TRANSFER` (`amount: 1000`) -> `200 APPROVE` (`matched_rules: []`).

---

## 3. Concurrency / Rush Hour (12 marks)

### Trap Coverage
- **3.1** 25 simultaneous requests for the same `account_id` arriving concurrently (out of `seq` order in flight): strict `seq` execution order, zero negative balances, zero double-spends, exact `balance_after` per `seq`.

### Night `S-C01` `[Wave 1: T3 Gateway + T2 Compiler | Wave 2: E2E]` — 25-Request Concurrent Rush Hour on One Account (`balance: 50000`)

**Delivery schedule:**
1. Send `seq 1` (`SESSION_START`) alone and await `200 ACK`.
2. Fire `seq 2..26` (25 `BILL_PAY` requests, `amount: 5000` each) **simultaneously** in a single burst (e.g., shuffled arrival order `[14, 2, 26, 7, 19, 3, ...]`, 0–20 ms jitter).
3. Send `seq 27` (`SESSION_END`).

#### `seq 1` — `SESSION_START`
```json
{
  "session_id": "S-C01",
  "seq": 1,
  "type": "SESSION_START",
  "ts": "2026-12-10T22:00:00+06:00",
  "received_at": "2026-12-10T22:00:00+06:00",
  "config": {
    "night_start": "2026-12-10T22:00:00+06:00",
    "night_end": "2026-12-11T04:00:00+06:00",
    "hold_capacity_per_hour": 50,
    "gap_timeout_ms": 1500,
    "accounts": [
      { "account_id": "A-1", "customer_id": "C-1", "balance": 50000 }
    ],
    "rules": {
      "version": "R-RUSH",
      "default": { "decision": "APPROVE", "reason": "NONE" },
      "rules": [
        {
          "id": "R-OK",
          "priority": 10,
          "enabled": true,
          "text": "If the transaction amount is 5000 Taka or more, then approve it with no fraud reason, and don't check any further rules."
        }
      ]
    }
  }
}
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

#### `seq k` (`k = 2..26`, `ts = 22:00:00 + k seconds`) — `BILL_PAY`
*(Template for `k = 2..26`; e.g., `seq 2` has `ts: "2026-12-10T22:00:02+06:00"`, ..., `seq 26` has `ts: "2026-12-10T22:00:26+06:00"`.)*
```json
{
  "session_id": "S-C01",
  "seq": 2,
  "type": "BILL_PAY",
  "ts": "2026-12-10T22:00:02+06:00",
  "received_at": "2026-12-10T22:00:02+06:00",
  "customer": {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 365,
    "last_active_days": 1,
    "avg_monthly_out": 30000,
    "home_geo": "Dhaka"
  },
  "account_id": "A-1",
  "amount": 5000,
  "biller_category": "UTILITY"
}
```
- **Expected for `seq = 2..11` (first 10 in `seq` order):**
  `200` `{"decision":"APPROVE","reason_codes":["NONE"],"matched_rules":["R-OK"],"actions":[],"balance_after": 50000 - (seq - 1) * 5000, "facts":{}, "explanation":"..."}`
  *(Specifically: `seq 2 -> 45000`, `seq 3 -> 40000`, ..., `seq 11 -> 0`.)*
- **Expected for `seq = 12..26` (remaining 15 in `seq` order):**
  `200` `{"decision":"DECLINE","reason_codes":["INSUFFICIENT_FUNDS"],"matched_rules":[],"actions":[],"balance_after":0,"explanation":"..."}`
  *(Failed at Step 3; `balance_after` never goes negative.)*

#### `seq 27` — `SESSION_END`
```json
{ "session_id": "S-C01", "seq": 27, "type": "SESSION_END", "ts": "2026-12-10T22:01:00+06:00", "received_at": "2026-12-10T22:01:00+06:00" }
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

---

## 4. Out-of-Order & Gap Handling (12 marks)

### Trap Coverage
- **4.1** OOO wave staggered by 75 ms (`seq` 4, then 3, then 2): `seq 4` waits for `seq 2` and `seq 3` and sees their history.
- **4.2** Permanently dropped `seq 5`: server waits `gap_timeout_ms` (`1500 ms`), gives up `seq 5`, processes `seq 6`, and returns `409 {"error":"STALE_SEQ"}` when `seq 5` arrives `>= 4000 ms` later.
- **4.3** Dropped `seq 5` MUST NOT appear in feature history for `seq 7`.

### Night `S-O01` `[Wave 1: T3 Gateway + T2 Compiler | Wave 2: E2E]` — OOO Stagger Wave + Dropped `seq 5` + Late `STALE_SEQ`

#### `seq 1` — `SESSION_START` (sent alone, `wave: "seq"`)
```json
{
  "session_id": "S-O01",
  "seq": 1,
  "type": "SESSION_START",
  "ts": "2026-12-10T22:00:00+06:00",
  "received_at": "2026-12-10T22:00:00+06:00",
  "config": {
    "night_start": "2026-12-10T22:00:00+06:00",
    "night_end": "2026-12-11T04:00:00+06:00",
    "hold_capacity_per_hour": 5,
    "gap_timeout_ms": 1500,
    "accounts": [
      { "account_id": "A-1", "customer_id": "C-1", "balance": 30000 }
    ],
    "rules": {
      "version": "R-OOO",
      "default": { "decision": "APPROVE", "reason": "NONE" },
      "rules": [
        {
          "id": "R-FAILS",
          "priority": 10,
          "enabled": true,
          "text": "If the customer has failed to log in 2 or more times in the 30 minutes before this event, then decline it as an account takeover, and don't check any further rules."
        },
        {
          "id": "R-FAIL1",
          "priority": 20,
          "enabled": true,
          "text": "If the customer has failed to log in 1 or more times in the 30 minutes before this event, then hold it for the analysts as an account takeover, and don't check any further rules."
        }
      ]
    }
  }
}
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

#### OOO Wave (`order: [4, 3, 2]`, 75 ms stagger between concurrent launches)

1. **Send first (`t = 0 ms`):** `seq 4` — `TRANSFER` (`22:05:00`, `amount: 5000`)
```json
{
  "session_id": "S-O01",
  "seq": 4,
  "type": "TRANSFER",
  "ts": "2026-12-10T22:05:00+06:00",
  "received_at": "2026-12-10T22:05:05+06:00",
  "customer": {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 365,
    "last_active_days": 1,
    "avg_monthly_out": 20000,
    "home_geo": "Dhaka"
  },
  "account_id": "A-1",
  "amount": 5000,
  "rail": "NPSB",
  "device_id": "D-1",
  "geo": "Dhaka",
  "counterparty": { "account_id": "X-1", "bank": "EBL", "name": "Payee", "first_seen": null }
}
```
2. **Send second (`t = 75 ms`):** `seq 3` — `LOGIN` (`22:03:00`, `success: false`)
```json
{
  "session_id": "S-O01",
  "seq": 3,
  "type": "LOGIN",
  "ts": "2026-12-10T22:03:00+06:00",
  "received_at": "2026-12-10T22:03:04+06:00",
  "customer": {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 365,
    "last_active_days": 1,
    "avg_monthly_out": 20000,
    "home_geo": "Dhaka"
  },
  "device_id": "D-1",
  "geo": "Dhaka",
  "success": false
}
```
3. **Send third (`t = 150 ms`):** `seq 2` — `LOGIN` (`22:02:00`, `success: true`)
```json
{
  "session_id": "S-O01",
  "seq": 2,
  "type": "LOGIN",
  "ts": "2026-12-10T22:02:00+06:00",
  "received_at": "2026-12-10T22:02:01+06:00",
  "customer": {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 365,
    "last_active_days": 1,
    "avg_monthly_out": 20000,
    "home_geo": "Dhaka"
  },
  "device_id": "D-1",
  "geo": "Dhaka",
  "success": true
}
```
- **Expected (`seq 2`):** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`
- **Expected (`seq 3`):** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`
- **Expected (`seq 4`):** `200`
```json
{
  "decision": "HOLD",
  "reason_codes": ["ACCOUNT_TAKEOVER"],
  "matched_rules": ["R-FAIL1"],
  "actions": [],
  "balance_after": 25000,
  "facts": { "f.failed_logins_30m": 1 },
  "explanation": "..."
}
```

#### Dropped `seq 5` Gap + Late Arrival (`409 STALE_SEQ`)

4. **Send (`wave: "seq"`):** `seq 6` — `TRANSFER` (`22:08:00`, `amount: 3000`; `seq 5` NOT sent yet)
```json
{
  "session_id": "S-O01",
  "seq": 6,
  "type": "TRANSFER",
  "ts": "2026-12-10T22:08:00+06:00",
  "received_at": "2026-12-10T22:08:01+06:00",
  "customer": {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 365,
    "last_active_days": 1,
    "avg_monthly_out": 20000,
    "home_geo": "Dhaka"
  },
  "account_id": "A-1",
  "amount": 3000,
  "rail": "NPSB",
  "device_id": "D-1",
  "geo": "Dhaka",
  "counterparty": { "account_id": "X-1", "bank": "EBL", "name": "Payee", "first_seen": "2026-12-10" }
}
```
- **Expected (`seq 6`, completes after ~1500 ms gap timeout):** `200`
```json
{
  "decision": "HOLD",
  "reason_codes": ["ACCOUNT_TAKEOVER"],
  "matched_rules": ["R-FAIL1"],
  "actions": [],
  "balance_after": 22000,
  "facts": { "f.failed_logins_30m": 1 },
  "explanation": "..."
}
```

5. **Wait `4500 ms` (`>= 4 s` after `seq 5` was given up), then send late `seq 5` (`LOGIN`, `success: false`):**
```json
{
  "session_id": "S-O01",
  "seq": 5,
  "type": "LOGIN",
  "ts": "2026-12-10T22:06:00+06:00",
  "received_at": "2026-12-10T22:13:00+06:00",
  "customer": {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 365,
    "last_active_days": 1,
    "avg_monthly_out": 20000,
    "home_geo": "Dhaka"
  },
  "device_id": "D-1",
  "geo": "Dhaka",
  "success": false
}
```
- **Expected (`seq 5`):** `409` `{"error":"STALE_SEQ"}`

6. **Send (`wave: "seq"`):** `seq 7` — `TRANSFER` (`22:10:00`, `amount: 2000`) to verify `seq 5` did NOT enter history:
```json
{
  "session_id": "S-O01",
  "seq": 7,
  "type": "TRANSFER",
  "ts": "2026-12-10T22:10:00+06:00",
  "received_at": "2026-12-10T22:10:01+06:00",
  "customer": {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 365,
    "last_active_days": 1,
    "avg_monthly_out": 20000,
    "home_geo": "Dhaka"
  },
  "account_id": "A-1",
  "amount": 2000,
  "rail": "NPSB",
  "device_id": "D-1",
  "geo": "Dhaka",
  "counterparty": { "account_id": "X-1", "bank": "EBL", "name": "Payee", "first_seen": "2026-12-10" }
}
```
- **Expected (`seq 7`):** `200`
```json
{
  "decision": "HOLD",
  "reason_codes": ["ACCOUNT_TAKEOVER"],
  "matched_rules": ["R-FAIL1"],
  "actions": [],
  "balance_after": 20000,
  "facts": { "f.failed_logins_30m": 1 },
  "explanation": "..."
}
```
*(If `seq 5` had polluted history, `f.failed_logins_30m` would be `2` and `R-FAILS` would have fired `DECLINE`!)*

7. **`seq 8` — `SESSION_END`:** `{"session_id":"S-O01","seq":8,"type":"SESSION_END","ts":"2026-12-10T22:15:00+06:00","received_at":"2026-12-10T22:15:00+06:00"}` -> `200 ACK`.

---

## 5. Consequences / Taka Saved & Analyst Verdicts (12 marks)

### Trap Coverage
- **5.1** `ANALYST_VERDICT` (`LEGIT` vs `FRAUD`) on open `HOLD` (including `INTERNAL` transfer crediting receiver ONLY on `LEGIT`).
- **5.2** Verdict on already-resolved `HOLD`, non-`HOLD` (`APPROVE`/`DECLINE`), non-money event (`LOGIN`), or future/missing `ref_seq`: zero money effect.
- **5.3** `FRAUD` verdict on ANY `TRANSFER` (even `APPROVE` or `DECLINE`) marks `counterparty.confirmed_fraud = true` for all later transfers to that payee; repeated verdicts change nothing more.
- **5.4** Taka Saved metric: `Saved = Taka_of_fraud_held_or_declined - 1.5 * Taka_of_legit_held_or_declined`.

### Night `S-V01` `[Wave 1: T3 Gateway + T2 Compiler | Wave 2: E2E]` — Analyst Verdicts, `INTERNAL` Settlement & `confirmed_fraud`

**Delivery order:** Sequential (`seq` 1..13).

#### `seq 1` — `SESSION_START`
```json
{
  "session_id": "S-V01",
  "seq": 1,
  "type": "SESSION_START",
  "ts": "2026-12-10T22:00:00+06:00",
  "received_at": "2026-12-10T22:00:00+06:00",
  "config": {
    "night_start": "2026-12-10T22:00:00+06:00",
    "night_end": "2026-12-11T04:00:00+06:00",
    "hold_capacity_per_hour": 10,
    "gap_timeout_ms": 1500,
    "accounts": [
      { "account_id": "A-1", "customer_id": "C-1", "balance": 50000 },
      { "account_id": "A-2", "customer_id": "C-2", "balance": 10000 }
    ],
    "rules": {
      "version": "R-VER",
      "default": { "decision": "APPROVE", "reason": "NONE" },
      "rules": [
        {
          "id": "R-CF",
          "priority": 10,
          "enabled": true,
          "text": "If the bank's analysts have confirmed this payee as a fraudster, then decline it as mule activity, and don't check any further rules."
        },
        {
          "id": "R-HOLD-AMT",
          "priority": 20,
          "enabled": true,
          "text": "If the transaction amount is 20000 Taka or more, then hold it for the analysts as mule activity, and don't check any further rules."
        }
      ]
    }
  }
}
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

#### `seq 2` — `TRANSFER` `A-1` -> `A-2` (`INTERNAL`, `20000` -> `HOLD`)
```json
{
  "session_id": "S-V01",
  "seq": 2,
  "type": "TRANSFER",
  "ts": "2026-12-10T22:02:00+06:00",
  "received_at": "2026-12-10T22:02:00+06:00",
  "customer": {
    "id": "C-1", "segment": "SALARIED", "age_band": "26-35",
    "account_age_days": 365, "last_active_days": 1, "avg_monthly_out": 30000, "home_geo": "Dhaka"
  },
  "account_id": "A-1",
  "amount": 20000,
  "rail": "INTERNAL",
  "device_id": "D-1",
  "geo": "Dhaka",
  "counterparty": { "account_id": "A-2", "bank": "Byte City Bank", "name": "C2", "first_seen": null }
}
```
- **Expected:** `200`
```json
{
  "decision": "HOLD",
  "reason_codes": ["MULE_ACTIVITY"],
  "matched_rules": ["R-HOLD-AMT"],
  "actions": [],
  "balance_after": 30000,
  "facts": { "counterparty.confirmed_fraud": false },
  "explanation": "..."
}
```

#### `seq 3` — `BILL_PAY` on `A-2` (`amount: 15000`, proves held `INTERNAL` did NOT credit `A-2` yet!)
```json
{
  "session_id": "S-V01",
  "seq": 3,
  "type": "BILL_PAY",
  "ts": "2026-12-10T22:03:00+06:00",
  "received_at": "2026-12-10T22:03:00+06:00",
  "customer": {
    "id": "C-2", "segment": "SALARIED", "age_band": "26-35",
    "account_age_days": 365, "last_active_days": 1, "avg_monthly_out": 10000, "home_geo": "Dhaka"
  },
  "account_id": "A-2",
  "amount": 15000,
  "biller_category": "GAS"
}
```
- **Expected:** `200` `{"decision":"DECLINE","reason_codes":["INSUFFICIENT_FUNDS"],"matched_rules":[],"actions":[],"balance_after":10000,"explanation":"..."}`

#### `seq 4` — `ANALYST_VERDICT` (`ref_seq: 2`, `LEGIT` -> captures & credits `A-2` to `30000`)
```json
{ "session_id": "S-V01", "seq": 4, "type": "ANALYST_VERDICT", "ts": "2026-12-10T22:04:00+06:00", "received_at": "2026-12-10T22:04:00+06:00", "ref_seq": 2, "verdict": "LEGIT" }
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

#### `seq 5` — `ANALYST_VERDICT` (`ref_seq: 2`, repeated `LEGIT` on already-resolved hold -> zero money effect)
```json
{ "session_id": "S-V01", "seq": 5, "type": "ANALYST_VERDICT", "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00", "ref_seq": 2, "verdict": "LEGIT" }
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}` (no double-credit to `A-2`!)

#### `seq 6` — `BILL_PAY` on `A-2` (`amount: 15000`, succeeds because `seq 4` credited `A-2` to `30000`)
```json
{
  "session_id": "S-V01",
  "seq": 6,
  "type": "BILL_PAY",
  "ts": "2026-12-10T22:06:00+06:00",
  "received_at": "2026-12-10T22:06:00+06:00",
  "customer": {
    "id": "C-2", "segment": "SALARIED", "age_band": "26-35",
    "account_age_days": 365, "last_active_days": 1, "avg_monthly_out": 10000, "home_geo": "Dhaka"
  },
  "account_id": "A-2",
  "amount": 15000,
  "biller_category": "GAS"
}
```
- **Expected:** `200` `{"decision":"APPROVE","reason_codes":["NONE"],"matched_rules":[],"actions":[],"balance_after":15000,"facts":{"counterparty.confirmed_fraud":null},"explanation":"..."}`

#### `seq 7` — `TRANSFER` `A-1` -> `X-MULE` (`amount: 5000`, `APPROVE`)
```json
{
  "session_id": "S-V01",
  "seq": 7,
  "type": "TRANSFER",
  "ts": "2026-12-10T22:07:00+06:00",
  "received_at": "2026-12-10T22:07:00+06:00",
  "customer": {
    "id": "C-1", "segment": "SALARIED", "age_band": "26-35",
    "account_age_days": 365, "last_active_days": 1, "avg_monthly_out": 30000, "home_geo": "Dhaka"
  },
  "account_id": "A-1",
  "amount": 5000,
  "rail": "NPSB",
  "device_id": "D-1",
  "geo": "Dhaka",
  "counterparty": { "account_id": "X-MULE", "bank": "City Bank", "name": "Mule", "first_seen": null }
}
```
- **Expected:** `200` `{"decision":"APPROVE","reason_codes":["NONE"],"matched_rules":[],"actions":[],"balance_after":25000,"facts":{"counterparty.confirmed_fraud":false},"explanation":"..."}`

#### `seq 8` — `ANALYST_VERDICT` (`ref_seq: 7`, `FRAUD` on an `APPROVE`d `TRANSFER`: zero balance refund, marks `X-MULE` `confirmed_fraud = true`)
```json
{ "session_id": "S-V01", "seq": 8, "type": "ANALYST_VERDICT", "ts": "2026-12-10T22:08:00+06:00", "received_at": "2026-12-10T22:08:00+06:00", "ref_seq": 7, "verdict": "FRAUD" }
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

#### `seq 9` — `TRANSFER` `A-1` -> `X-MULE` (`amount: 1000`, caught by `counterparty.confirmed_fraud == true`)
```json
{
  "session_id": "S-V01",
  "seq": 9,
  "type": "TRANSFER",
  "ts": "2026-12-10T22:09:00+06:00",
  "received_at": "2026-12-10T22:09:00+06:00",
  "customer": {
    "id": "C-1", "segment": "SALARIED", "age_band": "26-35",
    "account_age_days": 365, "last_active_days": 1, "avg_monthly_out": 30000, "home_geo": "Dhaka"
  },
  "account_id": "A-1",
  "amount": 1000,
  "rail": "NPSB",
  "device_id": "D-1",
  "geo": "Dhaka",
  "counterparty": { "account_id": "X-MULE", "bank": "City Bank", "name": "Mule", "first_seen": "2026-12-10" }
}
```
- **Expected:** `200` `{"decision":"DECLINE","reason_codes":["MULE_ACTIVITY"],"matched_rules":["R-CF"],"actions":[],"balance_after":25000,"facts":{"counterparty.confirmed_fraud":true},"explanation":"..."}`

#### `seq 10` — `TRANSFER` `A-1` -> `X-HOLD-FRAUD` (`amount: 20000` -> `HOLD`, `balance_after: 5000`)
```json
{
  "session_id": "S-V01",
  "seq": 10,
  "type": "TRANSFER",
  "ts": "2026-12-10T22:10:00+06:00",
  "received_at": "2026-12-10T22:10:00+06:00",
  "customer": {
    "id": "C-1", "segment": "SALARIED", "age_band": "26-35",
    "account_age_days": 365, "last_active_days": 1, "avg_monthly_out": 30000, "home_geo": "Dhaka"
  },
  "account_id": "A-1",
  "amount": 20000,
  "rail": "NPSB",
  "device_id": "D-1",
  "geo": "Dhaka",
  "counterparty": { "account_id": "X-HOLD-FRAUD", "bank": "EBL", "name": "Fraud", "first_seen": null }
}
```
- **Expected:** `200` `{"decision":"HOLD","reason_codes":["MULE_ACTIVITY"],"matched_rules":["R-HOLD-AMT"],"actions":[],"balance_after":5000,"facts":{"counterparty.confirmed_fraud":false},"explanation":"..."}`

#### `seq 11` — `ANALYST_VERDICT` (`ref_seq: 10`, `FRAUD` -> releases `20000` back to `A-1`, restoring balance to `25000`)
```json
{ "session_id": "S-V01", "seq": 11, "type": "ANALYST_VERDICT", "ts": "2026-12-10T22:11:00+06:00", "received_at": "2026-12-10T22:11:00+06:00", "ref_seq": 10, "verdict": "FRAUD" }
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

#### `seq 12` — `ANALYST_VERDICT` on future `ref_seq: 999` (`FRAUD` -> no-op)
```json
{ "session_id": "S-V01", "seq": 12, "type": "ANALYST_VERDICT", "ts": "2026-12-10T22:12:00+06:00", "received_at": "2026-12-10T22:12:00+06:00", "ref_seq": 999, "verdict": "FRAUD" }
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

#### `seq 13` — `TRANSFER` `A-1` -> `X-HOLD-FRAUD` (`amount: 25000` -> proves `20000` was refunded and `X-HOLD-FRAUD` is `confirmed_fraud`)
```json
{
  "session_id": "S-V01",
  "seq": 13,
  "type": "TRANSFER",
  "ts": "2026-12-10T22:13:00+06:00",
  "received_at": "2026-12-10T22:13:00+06:00",
  "customer": {
    "id": "C-1", "segment": "SALARIED", "age_band": "26-35",
    "account_age_days": 365, "last_active_days": 1, "avg_monthly_out": 30000, "home_geo": "Dhaka"
  },
  "account_id": "A-1",
  "amount": 25000,
  "rail": "NPSB",
  "device_id": "D-1",
  "geo": "Dhaka",
  "counterparty": { "account_id": "X-HOLD-FRAUD", "bank": "EBL", "name": "Fraud", "first_seen": null }
}
```
- **Expected:** `200` `{"decision":"DECLINE","reason_codes":["MULE_ACTIVITY"],"matched_rules":["R-CF"],"actions":[],"balance_after":25000,"facts":{"counterparty.confirmed_fraud":true},"explanation":"..."}`

#### `seq 14` — `SESSION_END`
```json
{ "session_id": "S-V01", "seq": 14, "type": "SESSION_END", "ts": "2026-12-10T22:15:00+06:00", "received_at": "2026-12-10T22:15:00+06:00" }
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

**Taka Saved Check (`S-V01`, assuming ground-truth fraud on `seq 7, 9, 10, 13` and legit on `seq 2, 3, 6`):**
- Legit payments held/declined: `seq 2` (`20000`; `seq 3` failed funds) -> `1.5 * 20000 = 30000` penalty.
- Fraud payments held/declined: `seq 9` (`1000`), `seq 10` (`20000`), `seq 13` (`25000`) (`seq 7` was `APPROVE`d, so `0` saved there) -> `46000` saved.
- `Saved_correct = 46000 - 30000 = 16000` Taka. Matching all official rules yields `Saved_you / Saved_correct = 1.0`.

---

## 6. Ledger, Hold Capacity & Freeze (10 marks)

### Trap Coverage
- **6.1** Exact 7-step pipeline ordering: Money-In -> Frozen (`ACCOUNT_FROZEN`) -> Insufficient Funds (`INSUFFICIENT_FUNDS`) -> Rules -> Hold Capacity -> Freeze -> Apply.
- **6.2** `hold_capacity_per_hour` per Dhaka clock hour (`22` vs `23`); resolving a `HOLD` does NOT restore capacity; exceeded capacity turns `HOLD` -> `APPROVE` with `reason_codes: ["HOLD_CAPACITY_EXCEEDED"]` while keeping `matched_rules`.
- **6.3** `FREEZE` triggers ONLY when final decision is `DECLINE` and a matched `DECLINE` rule has `freeze: true`; freeze is permanent; `SALARY_CREDIT`/`REMITTANCE_IN` still credit frozen accounts.

### Night `S-L01` `[Wave 1: T3 Gateway + T2 Compiler | Wave 2: E2E]` — Hold Capacity, Freeze & Pipeline Order

**Delivery order:** Sequential (`seq` 1..10).

#### `seq 1` — `SESSION_START`
```json
{
  "session_id": "S-L01",
  "seq": 1,
  "type": "SESSION_START",
  "ts": "2026-12-10T22:00:00+06:00",
  "received_at": "2026-12-10T22:00:00+06:00",
  "config": {
    "night_start": "2026-12-10T22:00:00+06:00",
    "night_end": "2026-12-11T04:00:00+06:00",
    "hold_capacity_per_hour": 1,
    "gap_timeout_ms": 1500,
    "accounts": [
      { "account_id": "A-1", "customer_id": "C-1", "balance": 20000 }
    ],
    "rules": {
      "version": "R-LED",
      "default": { "decision": "APPROVE", "reason": "NONE" },
      "rules": [
        {
          "id": "R-FREEZE",
          "priority": 10,
          "enabled": true,
          "text": "If the memo contains any of these, ignoring case: \"scam\", then decline it as a social engineering scam, freeze the account, and don't check any further rules."
        },
        {
          "id": "R-HOLD",
          "priority": 20,
          "enabled": true,
          "text": "If the transaction amount is 5000 Taka or more, then hold it for the analysts as an account takeover, and don't check any further rules."
        }
      ]
    }
  }
}
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

#### `seq 2` — `BILL_PAY` (`22:05:00`, `amount: 5000` -> uses hour-`22` hold slot `1/1`)
```json
{
  "session_id": "S-L01", "seq": 2, "type": "BILL_PAY",
  "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00",
  "customer": { "id": "C-1", "segment": "GENERAL", "age_band": "36-45", "account_age_days": 365, "last_active_days": 1, "avg_monthly_out": 20000, "home_geo": "Dhaka" },
  "account_id": "A-1", "amount": 5000, "biller_category": "INTERNET"
}
```
- **Expected:** `200` `{"decision":"HOLD","reason_codes":["ACCOUNT_TAKEOVER"],"matched_rules":["R-HOLD"],"actions":[],"balance_after":15000,"facts":{},"explanation":"..."}`

#### `seq 3` — `ANALYST_VERDICT` (`ref_seq: 2`, `FRAUD` -> refunds `5000`, capacity stays `1/1`)
```json
{ "session_id": "S-L01", "seq": 3, "type": "ANALYST_VERDICT", "ts": "2026-12-10T22:10:00+06:00", "received_at": "2026-12-10T22:10:00+06:00", "ref_seq": 2, "verdict": "FRAUD" }
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

#### `seq 4` — `BILL_PAY` (`22:15:00`, `amount: 5000` -> `HOLD` flipped to `APPROVE` `HOLD_CAPACITY_EXCEEDED`)
```json
{
  "session_id": "S-L01", "seq": 4, "type": "BILL_PAY",
  "ts": "2026-12-10T22:15:00+06:00", "received_at": "2026-12-10T22:15:00+06:00",
  "customer": { "id": "C-1", "segment": "GENERAL", "age_band": "36-45", "account_age_days": 365, "last_active_days": 1, "avg_monthly_out": 20000, "home_geo": "Dhaka" },
  "account_id": "A-1", "amount": 5000, "biller_category": "INTERNET"
}
```
- **Expected:** `200` `{"decision":"APPROVE","reason_codes":["HOLD_CAPACITY_EXCEEDED"],"matched_rules":["R-HOLD"],"actions":[],"balance_after":15000,"facts":{},"explanation":"..."}`

#### `seq 5` — `BILL_PAY` (`23:01:00`, `amount: 5000` -> new Dhaka hour `23`, `HOLD` succeeds `1/1`)
```json
{
  "session_id": "S-L01", "seq": 5, "type": "BILL_PAY",
  "ts": "2026-12-10T23:01:00+06:00", "received_at": "2026-12-10T23:01:00+06:00",
  "customer": { "id": "C-1", "segment": "GENERAL", "age_band": "36-45", "account_age_days": 365, "last_active_days": 1, "avg_monthly_out": 20000, "home_geo": "Dhaka" },
  "account_id": "A-1", "amount": 5000, "biller_category": "ELECTRICITY"
}
```
- **Expected:** `200` `{"decision":"HOLD","reason_codes":["ACCOUNT_TAKEOVER"],"matched_rules":["R-HOLD"],"actions":[],"balance_after":10000,"facts":{},"explanation":"..."}`

#### `seq 6` — `MFS_CASHOUT` (`amount: 20000` > `available: 10000`, `memo: "scam"` -> Step 3 stops BEFORE Step 4!)
```json
{
  "session_id": "S-L01", "seq": 6, "type": "MFS_CASHOUT",
  "ts": "2026-12-10T23:05:00+06:00", "received_at": "2026-12-10T23:05:00+06:00",
  "customer": { "id": "C-1", "segment": "GENERAL", "age_band": "36-45", "account_age_days": 365, "last_active_days": 1, "avg_monthly_out": 20000, "home_geo": "Dhaka" },
  "account_id": "A-1", "amount": 20000, "agent_id": "AG-1", "geo": "Dhaka", "memo": "scam"
}
```
- **Expected:** `200` `{"decision":"DECLINE","reason_codes":["INSUFFICIENT_FUNDS"],"matched_rules":[],"actions":[],"balance_after":10000,"explanation":"..."}`
*(Crucial: `A-1` is NOT frozen because Step 3 ended the pipeline before `R-FREEZE`!)*

#### `seq 7` — `MFS_CASHOUT` (`amount: 1000`, `memo: "SCAM"` -> `R-FREEZE` fires & freezes `A-1`)
```json
{
  "session_id": "S-L01", "seq": 7, "type": "MFS_CASHOUT",
  "ts": "2026-12-10T23:10:00+06:00", "received_at": "2026-12-10T23:10:00+06:00",
  "customer": { "id": "C-1", "segment": "GENERAL", "age_band": "36-45", "account_age_days": 365, "last_active_days": 1, "avg_monthly_out": 20000, "home_geo": "Dhaka" },
  "account_id": "A-1", "amount": 1000, "agent_id": "AG-1", "geo": "Dhaka", "memo": "SCAM"
}
```
- **Expected:** `200` `{"decision":"DECLINE","reason_codes":["SOCIAL_ENGINEERING_SCAM"],"matched_rules":["R-FREEZE"],"actions":[{"type":"FREEZE","account_id":"A-1"}],"balance_after":10000,"facts":{},"explanation":"..."}`

#### `seq 8` — `SALARY_CREDIT` (`amount: 5000` -> credits frozen `A-1` at Step 1!)
```json
{
  "session_id": "S-L01", "seq": 8, "type": "SALARY_CREDIT",
  "ts": "2026-12-10T23:15:00+06:00", "received_at": "2026-12-10T23:15:00+06:00",
  "customer": { "id": "C-1", "segment": "GENERAL", "age_band": "36-45", "account_age_days": 365, "last_active_days": 1, "avg_monthly_out": 20000, "home_geo": "Dhaka" },
  "account_id": "A-1", "amount": 5000, "source": "Byte Corp"
}
```
- **Expected:** `200` `{"decision":"APPROVE","reason_codes":["NONE"],"matched_rules":[],"actions":[],"balance_after":15000,"explanation":"..."}`

#### `seq 9` — `BILL_PAY` (`amount: 100` -> Step 2 `ACCOUNT_FROZEN`)
```json
{
  "session_id": "S-L01", "seq": 9, "type": "BILL_PAY",
  "ts": "2026-12-10T23:20:00+06:00", "received_at": "2026-12-10T23:20:00+06:00",
  "customer": { "id": "C-1", "segment": "GENERAL", "age_band": "36-45", "account_age_days": 365, "last_active_days": 1, "avg_monthly_out": 20000, "home_geo": "Dhaka" },
  "account_id": "A-1", "amount": 100, "biller_category": "WATER"
}
```
- **Expected:** `200` `{"decision":"DECLINE","reason_codes":["ACCOUNT_FROZEN"],"matched_rules":[],"actions":[],"balance_after":15000,"explanation":"..."}`

#### `seq 10` — `SESSION_END`
```json
{ "session_id": "S-L01", "seq": 10, "type": "SESSION_END", "ts": "2026-12-10T23:25:00+06:00", "received_at": "2026-12-10T23:25:00+06:00" }
```
- **Expected:** `200` `{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`

---

## 7. Idempotency (9 marks)

### Trap Coverage
- **7.1** Exact duplicate `(session_id, seq)` (varying only `received_at`) returns the exact original `(status, body)` even after `RULES_UPDATE`, balance changes, `SESSION_END`, or `422 COMPILATION_FAILED`.
- **7.2** Same `(session_id, seq)` with any modified field (other than `received_at`) returns `409 {"error":"PAYLOAD_MISMATCH"}`.

### Night `S-I01` `[Wave 1: T3 Gateway + T2 Compiler | Wave 2: E2E]` — Replay Across `RULES_UPDATE` + `SESSION_END` + `PAYLOAD_MISMATCH`

**Delivery order:** Sequential.

1. **`seq 1` — `SESSION_START`** (`A-1` balance `50000`, `rules: []`, `default: APPROVE/NONE`) -> `200 ACK`.
2. **`seq 2` — `BILL_PAY`** (`A-1`, `amount: 10000`, `biller_category: "GAS"`, `ts: "2026-12-10T22:05:00+06:00"`, `received_at: "2026-12-10T22:05:01+06:00"`):
   - **Expected:** `200` `{"decision":"APPROVE","reason_codes":["NONE"],"matched_rules":[],"actions":[],"balance_after":40000,"facts":{},"explanation":"..."}`
3. **`seq 3` — `RULES_UPDATE`** (`rules: [{"id":"R-DEC-ALL","priority":10,"enabled":true,"text":"If the transaction amount is 1 Taka or more, then decline it as card testing, and don't check any further rules."}]`) -> `200 ACK`.
4. **`seq 4` — `SESSION_END`** (`ts: "2026-12-10T22:15:00+06:00"`) -> `200 ACK`.
5. **Duplicate of `seq 2`** (identical payload except `received_at: "2026-12-10T22:20:00+06:00"`, sent AFTER `RULES_UPDATE` and `SESSION_END`!):
   - **Expected:** `200` `{"decision":"APPROVE","reason_codes":["NONE"],"matched_rules":[],"actions":[],"balance_after":40000,"facts":{},"explanation":"..."}` *(MUST NOT decline under `R-DEC-ALL`, MUST NOT deduct `10000` again, MUST NOT return `UNKNOWN_SESSION` after `SESSION_END`!)*
6. **Modified `seq 2`** (same `session_id: "S-I01"`, `seq: 2`, `amount: 10001`):
   - **Expected:** `409` `{"error":"PAYLOAD_MISMATCH"}`
7. **Modified `seq 1`** (`SESSION_START` with `hold_capacity_per_hour: 9`):
   - **Expected:** `409` `{"error":"PAYLOAD_MISMATCH"}`
8. *(On `422`: if a `RULES_UPDATE` returned `422 {"error":"COMPILATION_FAILED"}` at `seq k`, replaying identical `seq k` MUST return `422 {"error":"COMPILATION_FAILED"}`, and modifying `seq k` MUST return `409 {"error":"PAYLOAD_MISMATCH"}`.)*

---

## 8. Validation (7 marks)

### Trap Coverage
- **8.1** All six `400` codes: `MALFORMED_JSON`, `MISSING_FIELD`, `INVALID_FIELD`, `UNKNOWN_TYPE`, `UNKNOWN_SESSION`, `UNKNOWN_ACCOUNT` (sender and `INTERNAL` counterparty).
- **8.2** `400` errors do NOT consume `seq`'s turn: a valid event at the same `seq` succeeds right after.
- **8.3** Optional `memo` (absent or `null`), nullable `counterparty.first_seen: null` (vs absent key -> `MISSING_FIELD`), and unknown extra fields on valid events are accepted.

### Night `S-VLD01` `[Wave 0: T8-1a | Wave 1: T3 Gateway | Wave 2: E2E]` — Exhaustive `400` Matrix + `seq 2` Turn Preservation

**Delivery order:** Sequential.

1. **`seq 1` — `SESSION_START`** (`session_id: "S-VLD01"`, `A-1` balance `10000`, `rules: []`) -> `200 ACK`.

2. **`T8-1a` (`MALFORMED_JSON`)** — send raw body `[1, 2]` (and `{not json`):
   - **Expected:** `400` `{"error":"MALFORMED_JSON"}`

3. **`T8-1b` (`UNKNOWN_TYPE`)** — `seq: 2`, `type: "WIRE_TRANSFER"`:
```json
{ "session_id": "S-VLD01", "seq": 2, "type": "WIRE_TRANSFER", "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00" }
```
   - **Expected:** `400` `{"error":"UNKNOWN_TYPE"}`

4. **`T8-1c` (`MISSING_FIELD` — omitted `counterparty.first_seen` key)**:
```json
{
  "session_id": "S-VLD01", "seq": 2, "type": "TRANSFER",
  "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00",
  "customer": { "id": "C-1", "segment": "GENERAL", "age_band": "26-35", "account_age_days": 100, "last_active_days": 1, "avg_monthly_out": 5000, "home_geo": "Dhaka" },
  "account_id": "A-1", "amount": 500, "rail": "NPSB", "device_id": "D-1", "geo": "Dhaka",
  "counterparty": { "account_id": "X-1", "bank": "EBL", "name": "Vendor" }
}
```
   - **Expected:** `400` `{"error":"MISSING_FIELD"}` *(Also test `customer.home_geo: null` -> `400 MISSING_FIELD`.)*

5. **`T8-1d` (`INVALID_FIELD` — `amount: true` / `amount: 0` / bad `ts`)**:
```json
{
  "session_id": "S-VLD01", "seq": 2, "type": "BILL_PAY",
  "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00",
  "customer": { "id": "C-1", "segment": "GENERAL", "age_band": "26-35", "account_age_days": 100, "last_active_days": 1, "avg_monthly_out": 5000, "home_geo": "Dhaka" },
  "account_id": "A-1", "amount": true, "biller_category": "GAS"
}
```
   - **Expected:** `400` `{"error":"INVALID_FIELD"}` *(Also verify `amount: 0`, `rail: "SWIFT"`, `ts: "2026-12-10T22:05:00Z"` -> `400 INVALID_FIELD`.)*

6. **`T8-1e` (`UNKNOWN_SESSION`)**:
```json
{
  "session_id": "S-NEVER-STARTED", "seq": 2, "type": "BILL_PAY",
  "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00",
  "customer": { "id": "C-1", "segment": "GENERAL", "age_band": "26-35", "account_age_days": 100, "last_active_days": 1, "avg_monthly_out": 5000, "home_geo": "Dhaka" },
  "account_id": "A-1", "amount": 500, "biller_category": "GAS"
}
```
   - **Expected:** `400` `{"error":"UNKNOWN_SESSION"}`

7. **`T8-1f` (`UNKNOWN_ACCOUNT` — source AND `INTERNAL` counterparty)**:
```json
{
  "session_id": "S-VLD01", "seq": 2, "type": "TRANSFER",
  "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00",
  "customer": { "id": "C-1", "segment": "GENERAL", "age_band": "26-35", "account_age_days": 100, "last_active_days": 1, "avg_monthly_out": 5000, "home_geo": "Dhaka" },
  "account_id": "A-1", "amount": 500, "rail": "INTERNAL", "device_id": "D-1", "geo": "Dhaka",
  "counterparty": { "account_id": "A-999", "bank": "Byte City Bank", "name": "Missing", "first_seen": null }
}
```
   - **Expected:** `400` `{"error":"UNKNOWN_ACCOUNT"}` *(And `account_id: "A-999"` -> `400 UNKNOWN_ACCOUNT`.)*

8. **Valid `seq 2` — `TRANSFER` (omits `memo`, `"first_seen": null`, extra ignored field `"debug_trace": "ok"`)**:
```json
{
  "session_id": "S-VLD01", "seq": 2, "type": "TRANSFER",
  "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00",
  "customer": { "id": "C-1", "segment": "GENERAL", "age_band": "26-35", "account_age_days": 100, "last_active_days": 1, "avg_monthly_out": 5000, "home_geo": "Dhaka" },
  "account_id": "A-1", "amount": 1000, "rail": "NPSB", "device_id": "D-1", "geo": "Dhaka",
  "counterparty": { "account_id": "X-1", "bank": "EBL", "name": "Vendor", "first_seen": null },
  "debug_trace": "ok"
}
```
   - **Expected:** `200` `{"decision":"APPROVE","reason_codes":["NONE"],"matched_rules":[],"actions":[],"balance_after":9000,"facts":{},"explanation":"..."}`

9. **`seq 3` — `SESSION_END`:** `200 ACK`.

---

## 9. Isolation (6 marks)

### Trap Coverage
- **9.1** 3 concurrent sessions (`S-ISO-A`, `S-ISO-B`, `S-ISO-C`) sharing colliding identifiers (`account_id: "A-1"`, `customer.id: "C-1"`, `card_id: "CARD-1"`, `counterparty.account_id: "X-1"`, `seq: 1..5`): zero leakage of balances, freezes, `confirmed_fraud`, hold capacity, or `f.*` history across sessions.

### Concurrent Nights `S-ISO-A`, `S-ISO-B`, `S-ISO-C` `[Wave 1: T3 Gateway + T2 Compiler | Wave 2: E2E]`

**Delivery schedule:** Run `SESSION_START` (`seq 1`) for all 3 sessions concurrently, then interleave `seq 2..5` across all 3 sessions concurrently.

| Session | Opening `A-1` | Ruleset Highlights | Events `seq 2..4` | Exact Expected Final Event (`seq 4` / `seq 5`) |
|---|---|---|---|---|
| `S-ISO-A` | `50000`, cap `5` | `R-FRZ`: memo `"scam"` -> `DECLINE` + `freeze`; `R-CF`: `confirmed_fraud` -> `DECLINE` | `seq 2`: `LOGIN` failed (`C-1`); `seq 3`: `TRANSFER` `A-1 -> X-1` (`5000`, memo `"scam"`) -> `DECLINE` + `FREEZE`; `seq 4`: `ANALYST_VERDICT` `ref_seq=3`, `FRAUD` | `seq 5` `BILL_PAY` (`100`): `200` `DECLINE ["ACCOUNT_FROZEN"]`, `balance_after: 50000` |
| `S-ISO-B` | `20000`, cap `0` | `R-CF`: `confirmed_fraud` -> `DECLINE`; `R-LOG`: `f.failed_logins_30m >= 1` -> `HOLD`; `R-H`: `amount >= 1000` -> `HOLD` | `seq 2`: `TRANSFER` `A-1 -> X-1` (`5000`, `memo: null`) | `seq 2` MUST see `confirmed_fraud: false`, `f.failed_logins_30m: 0`, `A-1` NOT frozen, and cap `0` flips `R-H` to `APPROVE ["HOLD_CAPACITY_EXCEEDED"]`, `balance_after: 15000` |
| `S-ISO-C` | `10000`, cap `5` | `R-CARD`: `f.card_cnt_5m >= 1` -> `DECLINE` | `seq 2`: `CARD_TXN` (`CARD-1`, `1000`); `seq 3`: `CARD_TXN` (`CARD-1`, `1000`) | `seq 2`: `f.card_cnt_5m == 0` -> `APPROVE`, `balance_after: 9000`; `seq 3`: `f.card_cnt_5m == 1` -> `DECLINE`, `balance_after: 9000` (must NOT see any `CARD-1` from other sessions) |

*(End all 3 with `seq = N` `SESSION_END` -> `200 ACK`, verifying zero cross-session state pollution.)*
