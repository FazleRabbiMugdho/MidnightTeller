# Track 2 Notes (Rule Compiler & Cache)

- **Critical-path storage:** Uses `MemoryRuleCache` + `NullJournal` + `NullRecovery` from `app/storage/__init__.py` (Supabase `T2 · Prompt 3` skipped on critical path per `docs/BUILD_PROMPT.md`).
- **Wiring compatibility:** `app/compiler/__init__.py:build_compiler(rule_cache, journal=None)` accepts optional `journal` so Wave 0 `app/wiring.py` works unmodified now and Wave 2 can pass `journal` if desired.
- **Softened number validator (`app/compiler/validators.py`):**
  - Handles all 5 age bands (`18-25`, `26-35`, `36-45`, `46-59`, `60+`) without turning hyphenated bands into negative numbers.
  - Whitelists age-band digits and feature-implicit numbers (`10000` for `f.dev_big_60m`, `100` for `f.small_card_10m`, window digits for `f.*`).
  - Logs unconsumed text numbers as warnings instead of hard-failing, preventing false `422 COMPILATION_FAILED` responses while still rejecting invented integer constants in `cond`.
- **Verification status:** Offline suite (`tests/track2`, 11/11) and `tools/compile_eval.py` (20/20 offline) pass. Live LLM evaluation (`tools/compile_eval.py --live`) requires `OPENAI_API_KEY` / `GOOGLE_API_KEY` in `.env` (not configured on this local machine).
