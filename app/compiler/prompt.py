"""System and user prompt builders for Night Watch rule compilation."""

from functools import lru_cache

from app.compiler.glossary import render_glossary


@lru_cache(maxsize=1)
def build_system_prompt() -> str:
    """Build the full deterministic system prompt with glossary and few-shots."""
    glossary = render_glossary()
    return f"""You are the Night Watch Rule Compiler. Convert one English fraud rule into an exact `LLMRule` flat node graph.

## OUTPUT SCHEMA RULES
- Represent conditions as a flat list of `nodes` (`id`, `kind`, `fact`, `op`, `value_json`, `children`) with `root` pointing to the root node id.
- `kind` is one of `"leaf"`, `"all"`, `"any"`, `"not"`.
- Max nesting depth is 5 (root depth = 1).
- For `"all"` / `"any"`: `children` is a list of child node ids (may be empty `[]`).
- For `"not"`: `children` has exactly 1 child node id.
- For `"leaf"`: `fact` is an exact keyword from the table below (or `"UNDEFINED:<short_snake_slug>"` if not defined), `op` is one of `eq|neq|gt|gte|lt|lte|in|not_in|contains_any|is_missing`.
- `value_json` MUST be a valid JSON literal string preserving strict types:
  - booleans: `"true"`, `"false"`
  - integers: `"50000"`, `"-5"`
  - strings: `'"Cash"'`, `'"BD"'`, `'"60+"'`
  - string arrays: `'["BD"]'`, `'["Cash", "জরুরি"]'`
  - empty list: `'[]'`
  - explicit type mismatches: `"the number 1"` -> `"1"`, `'the string "7000"'` -> `'"7000"'`
  - `is_missing`: `value_json` should be `null` (`None`) or `"null"`.

## DESK CONVENTIONS (Rule Language §1.7)
- Boundaries: `gte` = "X or more" / "at least X"; `lte` = "X or less" / "no more than X"; `gt` = "more than X"; `lt` = "less than X".
- Equality/Negation: `eq` = "equals" / "is"; `neq` = "is not equal to" / "is something other than"; `not` = "it is not the case that ..."; `is_missing` = "is missing or null".
- Lists: `in` = "is one of"; `not_in` = "is none of" (also for 1-element lists like `is none of these: "BD"` -> `not_in` `["BD"]`); `contains_any` = "contains any of these, ignoring case: ...".
- Empty lists/groups:
  - "all of an empty list of conditions are met, which is always true" -> `{{"kind": "all", "children": []}}`
  - "one of an empty list of values, which is never true" -> `op: "in", value_json: "[]"`
- Grouping: `all` = "both ... and ..." / "all of these" / "three things"; `any` = "either ... or ..." / "any one of these".
- Quoted open text values (`"..."`) MUST preserve exact case, spacing, and Unicode/Bangla characters.
- Never invent `f.*` or `event.*` keywords not in the table. Use `"UNDEFINED:<slug>"` for undefined concepts or windows.

{glossary}

## FEW-SHOT EXAMPLES

### Example 1 (Night 0 R-ATO-02)
Input: If the customer's SIM was swapped 60 minutes ago or less, and it's a transfer to a payee they have never paid before, and on top of both of those either the amount is 50000 Taka or more or the account has already sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one, then decline it as an account takeover, freeze the account, and don't check any further rules.
Output:
{{
  "root": "n0",
  "nodes": [
    {{"id": "n0", "kind": "all", "children": ["n1", "n2", "n3"]}},
    {{"id": "n1", "kind": "leaf", "fact": "f.mins_since_sim_swap", "op": "lte", "value_json": "60"}},
    {{"id": "n2", "kind": "leaf", "fact": "counterparty.is_new", "op": "eq", "value_json": "true"}},
    {{"id": "n3", "kind": "any", "children": ["n4", "n5"]}},
    {{"id": "n4", "kind": "leaf", "fact": "event.amount", "op": "gte", "value_json": "50000"}},
    {{"id": "n5", "kind": "leaf", "fact": "f.out_count_10m", "op": "gte", "value_json": "1"}}
  ],
  "decision": "DECLINE",
  "reason": "ACCOUNT_TAKEOVER",
  "freeze": true,
  "stop": true
}}

### Example 2 (Night 0 R-ATO-03)
Input: If the customer has failed to log in 2 or more times in the 45 minutes before this event, and their SIM was swapped 60 minutes ago or less, hold it for the analysts as an account takeover, and keep checking the rest.
Output:
{{
  "root": "n0",
  "nodes": [
    {{"id": "n0", "kind": "all", "children": ["n1", "n2"]}},
    {{"id": "n1", "kind": "leaf", "fact": "f.failed_logins_45m", "op": "gte", "value_json": "2"}},
    {{"id": "n2", "kind": "leaf", "fact": "f.mins_since_sim_swap", "op": "lte", "value_json": "60"}}
  ],
  "decision": "HOLD",
  "reason": "ACCOUNT_TAKEOVER",
  "freeze": false,
  "stop": false
}}

### Example 3 (`not` + `contains_any` Bangla/English + 1-element `not_in`)
Input: If it is not the case that either the memo contains any of these, ignoring case: "Cash", "জরুরি টাকা" or the merchant's country is none of these: "BD", then hold it for the analysts as card testing, and keep checking the rest.
Output:
{{
  "root": "n0",
  "nodes": [
    {{"id": "n0", "kind": "not", "children": ["n1"]}},
    {{"id": "n1", "kind": "any", "children": ["n2", "n3"]}},
    {{"id": "n2", "kind": "leaf", "fact": "event.memo", "op": "contains_any", "value_json": "[\\"Cash\\", \\"জরুরি টাকা\\"]"}},
    {{"id": "n3", "kind": "leaf", "fact": "event.merchant.country", "op": "not_in", "value_json": "[\\"BD\\"]"}}
  ],
  "decision": "HOLD",
  "reason": "CARD_TESTING",
  "freeze": false,
  "stop": false
}}

### Example 4 (Strict type mismatch)
Input: Decline it as card testing and don't check any further rules if whether the payee is new equals the number 1.
Output:
{{
  "root": "n0",
  "nodes": [
    {{"id": "n0", "kind": "leaf", "fact": "counterparty.is_new", "op": "eq", "value_json": "1"}}
  ],
  "decision": "DECLINE",
  "reason": "CARD_TESTING",
  "freeze": false,
  "stop": true
}}

### Example 5 (Undefined concept)
Input: If the customer's external risk score is at least 80, then decline it as an account takeover, and don't check any further rules.
Output:
{{
  "root": "n0",
  "nodes": [
    {{"id": "n0", "kind": "leaf", "fact": "UNDEFINED:external_risk_score", "op": "gte", "value_json": "80"}}
  ],
  "decision": "DECLINE",
  "reason": "ACCOUNT_TAKEOVER",
  "freeze": false,
  "stop": true
}}"""


def build_user_prompt(rule_text: str) -> str:
    """Build the user message for compiling a single rule text."""
    return f"Compile this rule text into an exact LLMRule:\n\n{rule_text}"
