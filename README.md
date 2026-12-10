# Night Watch — Byte City Bank Real-Time Fraud Rule Engine

Byte City AI Hackathon (RUET CSE Fest 2K27 · Mission 01). Night Watch enforces spoken-English fraud rules pushed mid-night over messy delivery streams (`GET /health`, `POST /decide`).

## Quickstart

```bash
uv sync
uv run uvicorn app.main:app --reload --workers 1
uv run pytest -q
```

> Always run Uvicorn with `--workers 1`: per-night state lives in process memory.

## Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `APP_ENV` | `dev` | Runtime environment label |
| `ADMIN_TOKEN` | unset (`404` on `/debug/*`) | Bearer header (`X-Admin-Token`) for debug routes |
| `SUPABASE_URL` | unset | Optional post-9:15 PM Supabase project URL |
| `SUPABASE_SERVICE_ROLE_KEY` | unset | Optional post-9:15 PM Supabase service role key |
| `OPENROUTER_API_KEY` | unset | Key for `openrouter/*` models (primary and fallback) |
| `GOOGLE_API_KEY` | unset | Key for `google/*` models (tertiary) |
| `GROQ_API_KEY` / `OPENAI_API_KEY` | unset | Keys for `groq/*` / `openai/*` models, if configured |
| `LLM_MODEL` | `openrouter/openai/gpt-4.1` (render.yaml) | Primary `instructor` model, starts at once |
| `LLM_FALLBACK_MODEL` | `openrouter/openai/gpt-4.1-mini` (render.yaml) | Hedge model, starts at 2.0 s or when primary fails |
| `LLM_TERTIARY_MODEL` | `google/gemini-2.5-flash` (render.yaml) | Last hedge, starts at 3.0 s or when earlier ones fail |
| `COMPILE_BUDGET_S` | `5.5` | Hard per-ruleset compilation deadline (seconds); every provider call runs up to it |
| `LLM_CALL_TIMEOUT_S` | `4.0` | Unused since hedged compile; kept for config compatibility |
| `SUPABASE_TIMEOUT_S` | `0.3` | Fail-open timeout for optional Supabase cache lookups |
| `SESSION_IDLE_EVICT_S` | `7200` | Idle session eviction threshold (seconds) |
| `LOG_LEVEL` | `INFO` | Python logging level |

## Repository Ownership (Zero-Conflict Tracks)

```text
night-watch/
├── README.md                                   [W0]  (W2 finalizes)
├── .gitignore                                  [W0]
├── .env.example                                [W0]
├── pyproject.toml                              [W0]  frozen
├── uv.lock                                     [W0]  frozen
├── Dockerfile                                  [W0]  frozen
├── render.yaml                                 [W0]  frozen
├── fixtures/
│   ├── night0.json                             [W0]  exact copy of problem_set/Night_Watch_Night_0.json
│   ├── compiled_rules.json                     [W0]  hand-compiled bodies for Night 0 texts
│   └── mock_engine_results.json                [W0]  EngineResult for S-014 seq 6
├── app/
│   ├── __init__.py                             [W0]
│   ├── main.py                                 [W0]  FastAPI app, lifespan, router mounting
│   ├── config.py                               [W0]  Settings (env)
│   ├── wiring.py                               [W0]  composition root (W2 only edits)
│   ├── contracts/                              [W0]  FROZEN shared contracts
│   │   ├── __init__.py
│   │   ├── events.py                           event types, enums, required fields
│   │   ├── responses.py                        ack(), error bodies, ERROR_STATUS
│   │   ├── rules.py                            RawRuleset, RuleBody, CompiledRule, CompiledRuleset, text_hash()
│   │   ├── engine.py                           HistoryEntry, EvalContext, EngineResult, RuleEngine
│   │   ├── compiler.py                         CompileResult, RuleCompiler
│   │   ├── storage.py                          JournalRecord, Journal, RuleCache, SessionRecovery
│   │   ├── gateway.py                          Gateway protocol, SessionSnapshot
│   │   ├── keywords.py                         full keyword table registry
│   │   └── timeutil.py                         ts parsing, Dhaka hour/date, floor minutes
│   ├── mocks/                                  [W0]
│   │   ├── __init__.py
│   │   ├── engine.py                           MockRuleEngine
│   │   ├── compiler.py                         MockRuleCompiler
│   │   ├── storage.py                          NullJournal, MemoryRuleCache, NullRecovery
│   │   └── gateway.py                          MockGateway (fixture-driven)
│   ├── routers/
│   │   ├── __init__.py                         [W0]
│   │   ├── core.py                             [W0]  /health, /decide (frozen)
│   │   ├── track1.py                           [T1]  /debug/engine/*
│   │   ├── track2.py                           [T2]  /debug/compiler/*, /console
│   │   └── track3.py                           [T3]  /debug/sessions/*
│   ├── engine/                                 [T1]  facts, feature_specs, features, evaluator, runner
│   ├── compiler/                               [T2]  schema, glossary, prompt, outcome, validators, convert, llm, service
│   ├── storage/                                [W0/T2] MemoryRuleCache + NullJournal default
│   ├── console/                                [T2]  optional Night Console
│   └── gateway/                                [T3]  errors, validation, session, sequencer, ledger, pipeline, gateway
├── tests/
│   ├── conftest.py                             [W0]
│   ├── track1/                                 [T1]
│   ├── track2/                                 [T2]
│   ├── track3/                                 [T3]
│   └── integration/                            [W2]
├── tools/
│   ├── replay.py                               [T1]
│   ├── scenarios/                              [T1]
│   ├── compile_eval.py                         [T2]
│   ├── compile_corpus.json                     [T2]
│   └── load_test.py                            [T3]
└── notes/
    ├── TRACK1_NOTES.md                         [T1]
    ├── TRACK2_NOTES.md                         [T2]
    └── TRACK3_NOTES.md                         [T3]
```

## AI Coding Assistants Used

- **Antigravity (Google DeepMind agentic coding assistant):** used for Wave 0 scaffolding, Track 1 rule engine & replay harness, Track 2 LLM rule compiler & live `compile_eval.py` tuning (`20/20`), `TESTCASES.md` & black-box test suite (`tests/test_night_watch.py`), Wave 2 integration (`app/wiring.py`, `tests/integration/test_e2e.py`), and deployment verification.
- **Claude Code / Codex:** used by teammates during parallel Wave 1 Track 3 (gateway, sequencer, ledger), provider fallback routing, and repository documentation.
