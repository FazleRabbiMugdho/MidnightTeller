"""Dynamic keyword glossary and disambiguation cheat-sheet for LLM prompts."""

from app.contracts.keywords import KEYWORDS, Keyword


def _format_group(title: str, items: list[Keyword]) -> str:
    lines = [f"### {title} ({len(items)})"]
    for kw in items:
        lines.append(f"- {kw.name} ({kw.type}): {kw.meaning}")
    return "\n".join(lines)


def render_glossary() -> str:
    """Render all 93 keywords from KEYWORDS plus disambiguation and enum mappings."""
    events = [kw for kw in KEYWORDS.values() if kw.kind == "event"]
    builtins = [kw for kw in KEYWORDS.values() if kw.kind == "builtin"]
    features = [kw for kw in KEYWORDS.values() if kw.kind == "feature"]

    disambiguation = """### DISAMBIGUATION CHEAT-SHEET (Use EXACT keyword names!)
- `f.out_count_10m` / `f.out_count_15m` / `f.out_count_20m` / `f.out_count_25m` / `f.out_count_30m` vs `f.out_cnt_60m`: 60 minutes uses `f.out_cnt_60m` (NOT `f.out_count_60m`!).
- `f.out_sum_30m` (earlier only, current NOT counted) vs `f.out_sum_30m_inc` ("including this one" / "current event also counts").
- `f.payers_60m` (60m, earlier only, current NOT counted) vs `f.senders_to_cp_60m` (60m, current ALSO counts) vs `f.senders_15m` (15m, current ALSO counts) vs `f.cp_senders_30m` (30m, current ALSO counts).
- Card payment counts by window: `f.card_cnt_5m` (5m), `f.card_count_10m` (10m), `f.card_txn_15m` (15m), `f.card_30m` (30m).
- `f.card_max_30m` (30m, earlier only, current NOT counted) vs `f.card_max_120m` (120m, current ALSO counts).
- `f.failed_25m` (25m) vs `f.failed_logins_20m` / `f.failed_logins_30m` / `f.failed_logins_45m` / `f.failed_logins_60m`.
- `f.cashouts_10m` (same `account_id`, 10m) vs `f.cash_count_60m` (same `customer.id`, 60m).
- `f.last_memo` (`TRANSFER` only) vs `f.last_out_memo` (`TRANSFER` or `MFS_CASHOUT`).
- `counterparty.mins_since_beneficiary_add` (built-in) vs `f.mins_since_*` (features).

### ENUM PHRASE MAPPINGS
- `event.customer.segment`: STUDENT, SALARIED, BUSINESS, ELDERLY ("elderly customers"), EXPAT_FAMILY, GENERAL.
- `event.customer.age_band`: "18-25", "26-35", "36-45", "46-59", "60+" ("aged 60 or more").
- `event.rail`: NPSB, BEFTN, RTGS ("sent by RTGS"), INTERNAL.
- `event.entry_mode`: ONLINE, POS.
- `event.verdict`: FRAUD, LEGIT.
- `event.type` values: LOGIN, DEVICE_CHANGE, SIM_SWAP, PASSWORD_RESET, BENEFICIARY_ADD, TRANSFER, MFS_CASHOUT, CARD_TXN, BILL_PAY, SALARY_CREDIT, REMITTANCE_IN, ANALYST_VERDICT.

### UNDEFINED CONCEPT RULE
- If a phrase refers to a metric, risk score, or time window NOT in the table above (e.g. "external risk score" or a 45-minute outgoing count), set `fact` to `"UNDEFINED:<short_snake_slug>"`. NEVER invent a `f.*` keyword not listed above."""

    return "\n\n".join(
        [
            _format_group("EVENT FIELDS", events),
            _format_group("BUILT-IN FACTS", builtins),
            _format_group("FEATURES", features),
            disambiguation,
        ]
    )
