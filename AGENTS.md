# AGENTS.md — Night Watch Collaboration & Engineering Guide

> **Mission:** **BYTE CITY | MISSION 01: NIGHT WATCH** — Real-time fraud rule engine exposing `GET /health` and `POST /decide` (`--workers 1`, 8 s per-request SLA, 100-mark rubric + Taka Saved tie-break).
> **Submission Lock:** **10 Dec 2026, 10:00 PM BST** (48-hour evaluation window follows until 12 Dec, 10:00 PM BST).

---

## 1. Source of Truth (Read Before Making Changes)

If any plan or code disagrees with the specification, **the specification wins**:

1. [docs/Night_Watch_Problem_Statement.md](docs/Night_Watch_Problem_Statement.md) — API contract, request/response schema, 7-step bank pipeline, scoring.
2. [docs/Night_Watch_Rule_Language.md](docs/Night_Watch_Rule_Language.md) — Rule AST, strict type semantics, §1.7 wording conventions, 93-keyword table.
3. [problem_set/Night_Watch_Night_0.json](problem_set/Night_Watch_Night_0.json) — Practice night (`S-014`) with exact expected responses.
4. [docs/BUILD_PROMPT.md](docs/BUILD_PROMPT.md) — Architecture, locked assumptions (`A1`–`A5`), and wave prompts.
5. [docs/TESTCASES.md](docs/TESTCASES.md) — Wave-by-wave verification gates (`Gate 0`–`Gate 2`) and 9-dimension black-box payloads.

---

## 2. Live Work Tracker (Prevent Duplicate Work)

Update the **Owner / Status** column when claiming or finishing a workstream. Always `git pull --ff-only origin main` before starting new work.

| Workstream | Owner | Branch | Status | Scope / Notes |
|---|---|---|---|---|
| **Wave 0** Foundation & Contracts | M3 | `main` | **DONE** (`dcfe6b2`) | `app/contracts/**` (FROZEN), `app/mocks/**`, `app/main.py`, `app/config.py`, `app/routers/core.py` |
| **Wave 1 · Track 1** Rule Engine & Replay | M1 | `track1-engine` | **MERGED** (`cffeb8c`) | `app/engine/**`, `app/routers/track1.py`, `tools/replay.py`, `tools/scenarios/**`, `tests/track1/**` |
| **Wave 1 · Track 2** LLM Compiler & Eval | M2 | `track2-compiler` | **MERGED** (`e20ebb0`) | `app/compiler/**`, `app/routers/track2.py`, `tools/compile_eval.py`, `tools/compile_corpus.json`, `tests/track2/**` |
| **Wave 1 · Track 3** Gateway, Ledger & Load | M3 | `track-3-gateway` | **MERGED** (`87ff90e`) | `app/gateway/**`, `app/routers/track3.py`, `tools/load_test.py`, `tests/track3/**` |
| **Black-Box Suite & Docs** | Team | `main` | **DONE** (`c4ab809`) | `docs/TESTCASES.md`, `tests/test_night_watch.py`, `pyproject.toml` markers |
| **Wave 2 · Integration & Wiring** | **OPEN (M3 + All)** | `main` | **TODO** | Wire `journal` into `build_compiler` in `app/wiring.py`, add `tests/integration/test_e2e.py`, run full offline + live suite |
| **Wave 2 · Live LLM Tuning** | **OPEN (M2)** | `main` | **TODO** | Add `.env` API keys, run `tools/compile_eval.py --live` (target `>= 19/20`, `p95 < 5500 ms`) |
| **Wave 2 · Prod Deploy & Submission** | **OPEN (All)** | `main` | **TODO** | Deploy `--workers 1` to Render (Singapore), run `replay.py --all` + `test_night_watch.py` vs HTTPS, finalize `README.md` AI list, record video, submit `< 10:00 PM`, flip repo **private -> public at 10:00–10:05 PM** |

---

## 3. File Ownership & Collaboration Protocol

1. **Frozen contracts:** Never modify `app/contracts/**`, `app/routers/core.py`, or `app/mocks/**` without team consensus.
2. **Disjoint module boundaries:**
   - **Engine (M1):** `app/engine/**`, `app/routers/track1.py`, `tools/replay.py`, `tools/scenarios/**`, `tests/track1/**`, `notes/TRACK1_NOTES.md`
   - **Compiler (M2):** `app/compiler/**`, `app/routers/track2.py`, `tools/compile_eval.py`, `tools/compile_corpus.json`, `tests/track2/**`, `notes/TRACK2_NOTES.md`
   - **Gateway (M3):** `app/gateway/**`, `app/routers/track3.py`, `tools/load_test.py`, `tests/track3/**`, `notes/TRACK3_NOTES.md`
   - **Integration (Wave 2 only):** `app/wiring.py`, `tests/integration/**`, `README.md`
3. **Cross-track coordination:** Record any cross-track dependency or spec nuance in `notes/TRACKn_NOTES.md` instead of editing another track's files.
4. **No duplicate effort:** Before writing a new test, helper, or script, check `tests/` and `tools/` first.

---

## 4. Non-Negotiable Invariants

- **Single worker only:** Run Uvicorn with `--workers 1`. All `SessionState` lives in process memory; multiple workers split sessions.
- **No Supabase on critical path:** Postgres/RLS/Storage earn 0 marks. Keep `app/storage/__init__.py` returning `MemoryRuleCache()`, `NullJournal()`, and `NullRecovery()`.
- **Strict JSON types:** `bool` is never `int` (`isinstance(True, int)` trap). Missing/type-mismatch leaves evaluate to `false` (including `neq` and `not_in`), and outer `not` flips `false` to `true`.
- **Timestamps & windows:** `ts` is strictly increasing with `seq` in `+06:00` (Dhaka). Never use `received_at` in rules or feature windows. Feature windows `[t - W, t]` are inclusive at both ends; `mins_since_*` floors to whole minutes.
- **Error turn semantics:** `400` errors mutate no state and do **not** consume `seq`'s turn; `422 COMPILATION_FAILED` **does** consume `seq`'s turn and duplicates return `422`.
- **Idle-only eviction:** Never evict a session merely because `session.ended == True`; post-`SESSION_END` duplicate deliveries must still return their stored response. Evict only when `idle > SESSION_IDLE_EVICT_S` (`7200s`).
- **Security & Repo Visibility:** Never commit `.env` or API keys. Keep the GitHub repository **private until 10:00 PM BST**, then switch it to **public between 10:00–10:05 PM BST**. List every AI coding assistant used in `README.md`.

---

## 5. Test Matrix & Verification Commands

Run all commands from the repo root using the project environment (`.venv\Scripts\python.exe` on Windows or `uv run --no-sync`).

| Gate / Suite | Command | Pass Criteria |
|---|---|---|
| **Wave 0 + All Unit Tracks** | `.\.venv\Scripts\python.exe -m pytest tests/test_wave0.py tests/track1 tests/track2 tests/track3 -q` | 100% green |
| **Compiler Offline Eval** | `.\.venv\Scripts\python.exe tools/compile_eval.py` | `20/20` |
| **Compiler Live Eval** *(needs `.env` keys)* | `.\.venv\Scripts\python.exe tools/compile_eval.py --live` | `>= 19/20`, `p95 < 5500 ms` |
| **Replay Harness** *(server running)* | `.\.venv\Scripts\python.exe tools/replay.py --base-url http://127.0.0.1:18000 --all --session-suffix W2` | Exit `0` (Night 0 + `S-T01`..`S-T05`) |
| **Load Test** *(server running)* | `.\.venv\Scripts\python.exe tools/load_test.py --base-url http://127.0.0.1:18000 --nights 5` | 0 `5xx`, 0 negative balances, `p95 < 1500 ms` |
| **Black-Box 9-Dimension Suite** | `$env:BASE_URL="http://127.0.0.1:18000"; .\.venv\Scripts\python.exe -m pytest tests/test_night_watch.py -v -s` | `13/13` passed, `100.00 / 100.00` scorecard, all requests `< 8000 ms` |

### 9-Dimension Scoring Weights (`tests/test_night_watch.py`)
`facts` (18) · `rules` (14) · `concurrency` (12) · `ooo` (12) · `verdicts` (12) · `ledger` (10) · `idempotency` (9) · `validation` (7) · `isolation` (6) = **100 marks** (+ Taka Saved tie-break).

---

## 6. Agent Execution Checklist

1. **Before coding:** Run `git status` and `git pull --ff-only origin main`; confirm which open task in Section 2 you own.
2. **During coding:** Keep changes minimal, typed, and scoped to your owned paths; preserve unrelated comments/docstrings.
3. **Before reporting done:** Run the relevant test gate(s) after your final edit and report only directly observed file paths, symbols, and command outputs.
4. **Never improvise:** Do not add unrequested fraud heuristics—enforce the spoken rule text verbatim.
