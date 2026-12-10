# AGENTS.md — Night Watch (Low-Token Agent & Team Guide)

> **Mission:** `GET /health` + `POST /decide` (`--workers 1`, 8 s SLA, 100 marks + Taka Saved). **Lock:** 10 Dec 2026, 10:00 PM BST.

## 0. Low-Token Auto-Context Protocol (READ FIRST)
1. **Sync state automatically:** Run `git pull --ff-only origin main; git log -n 5 --oneline` at task start.
2. **Do NOT re-read large docs:** Never read `problem_set/*.pdf`, `docs/BUILD_PROMPT.md`, or `docs/TESTCASES.md` in full—use `rg -n` and targeted `StartLine`/`EndLine` reads (< 120 lines) only when a specific spec detail is needed.
3. **Update this file:** When claiming or finishing an `OPEN` item below, update Section 1 and push.

## 1. Live Work Tracker
| Workstream | Owner | Status | Notes |
|---|---|---|---|
| **Wave 0** Foundation & Contracts | M3 | **DONE** (`dcfe6b2`) | `app/contracts/**` (FROZEN), `app/mocks/**`, `app/main.py` |
| **Wave 1 · T1** Rule Engine & Replay | M1 | **MERGED** (`cffeb8c`) | `app/engine/**`, `tools/replay.py`, `tools/scenarios/**` |
| **Wave 1 · T2** LLM Compiler & Eval | M2 | **MERGED** (`e20ebb0`) | `app/compiler/**`, `tools/compile_eval.py`, `tools/compile_corpus.json` |
| **Wave 1 · T3** Gateway, Ledger & Load | M3 | **MERGED** (`87ff90e`) | `app/gateway/**`, `tools/load_test.py` |
| **Black-Box Suite** | Team | **DONE** (`c4ab809`) | `tests/test_night_watch.py`, `docs/TESTCASES.md`, `pyproject.toml` |
| **Wave 2 · Integration & E2E** | M3 | **DONE** (`7e3a9c8`) | `app/wiring.py`, `tests/integration/test_e2e.py` (75 offline tests green) |
| **Wave 2 · Live LLM Tuning** | M2 | **DONE** | Hedged compile `openrouter/openai/gpt-4.1` > `gpt-4.1-mini` > `google/gemini-2.5-flash`; live eval 20/20, p95 3094 ms; black-box 100/100. Groq llama-3.3 retired (404); Groq free tier 8k TPM too small. **OpenRouter key needs credit (>= $10).** |
| **Wave 2 · Prod Deploy & Submit** | **IN PROGRESS** | **DEPLOYED** | Live at `https://midnightteller.onrender.com`; set Render env vars, verify HTTPS suite, submit `< 10:00 PM`, flip repo **private → public at 10:00–10:05 PM** |

## 2. Hard Invariants
- **`--workers 1` only:** `SessionState` is in-memory.
- **No Supabase on critical path:** Keep `app/storage/__init__.py` returning `MemoryRuleCache()`, `NullJournal()`, `NullRecovery()`.
- **Strict JSON types:** `bool != int`. Missing/type-mismatch -> `false` (including `neq`, `not_in`); outer `not` flips `false -> true`.
- **Timestamps:** `ts` strictly increasing in `+06:00`; never use `received_at` in rules/windows.
- **Errors & Eviction:** `400` does not consume `seq`; `422` consumes `seq`. Evict sessions ONLY when `idle > 7200s` (never on `ended == True`).
- **Security:** Never commit `.env` / keys. Keep repo **private until 10:00 PM BST**.

## 3. Verification Commands (`.venv\Scripts\python.exe`)
- **Offline Unit + E2E:** `.\.venv\Scripts\python.exe -m pytest tests/integration tests/track1 tests/track2 tests/track3 -m "not live" -q`
- **Compiler Offline / Live:** `.\.venv\Scripts\python.exe tools/compile_eval.py` (`20/20`) | `--live` (`>= 19/20`)
- **Replay / Load (server up):** `.\.venv\Scripts\python.exe tools/replay.py --base-url http://127.0.0.1:18000 --all --session-suffix W2` | `tools/load_test.py --base-url http://127.0.0.1:18000 --nights 5`
- **Black-Box 100-Mark Suite:** `$env:BASE_URL="http://127.0.0.1:18000"; .\.venv\Scripts\python.exe -m pytest tests/test_night_watch.py -v -s`
