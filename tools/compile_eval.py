"""Compiler accuracy benchmark against the 20-case §1.7 corpus."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import sys
from time import monotonic
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from rich.console import Console
from rich.table import Table

from app.compiler.outcome import parse_outcome
from app.compiler.service import RealRuleCompiler
from app.compiler.validators import validate_compiled
from app.contracts.keywords import UNDEFINED_PREFIX
from app.contracts.rules import RuleBody, Then
from app.mocks.storage import MemoryRuleCache

_CORPUS_PATH = Path(__file__).resolve().parent / "compile_corpus.json"


def _cond_equal(actual: Any, expected: Any, *, unordered: bool = False) -> bool:
    if type(actual) is not type(expected):
        return False
    if isinstance(actual, dict):
        if set(actual.keys()) != set(expected.keys()):
            return False
        if "fact" in actual:
            af, ef = actual["fact"], expected["fact"]
            facts_ok = (
                isinstance(af, str)
                and af.startswith(UNDEFINED_PREFIX)
                and isinstance(ef, str)
                and ef.startswith(UNDEFINED_PREFIX)
            ) or (af == ef)
            return (
                facts_ok
                and actual.get("op") == expected.get("op")
                and actual.get("value") == expected.get("value")
                and type(actual.get("value")) is type(expected.get("value"))
            )
        for key in ("all", "any"):
            if key in actual:
                ac, ec = actual[key], expected[key]
                if not isinstance(ac, list) or not isinstance(ec, list) or len(ac) != len(ec):
                    return False
                if not unordered:
                    return all(_cond_equal(a, e, unordered=False) for a, e in zip(ac, ec))
                used: set[int] = set()
                for a in ac:
                    match_idx = next(
                        (i for i, e in enumerate(ec) if i not in used and _cond_equal(a, e, unordered=True)),
                        None,
                    )
                    if match_idx is None:
                        return False
                    used.add(match_idx)
                return True
        if "not" in actual:
            return _cond_equal(actual["not"], expected["not"], unordered=unordered)
    return actual == expected


def _body_diff(actual: RuleBody, expected: RuleBody) -> tuple[bool, str]:
    exact_cond = _cond_equal(actual.when, expected.when, unordered=False)
    reordered_cond = _cond_equal(actual.when, expected.when, unordered=True)
    outcome_ok = actual.then == expected.then and actual.stop == expected.stop
    if exact_cond and outcome_ok:
        return True, "exact"
    if reordered_cond and outcome_ok:
        return True, "child-order differs"
    parts: list[str] = []
    if not reordered_cond:
        parts.append(f"when mismatch: {actual.when}")
    if actual.then != expected.then:
        parts.append(f"then mismatch: {actual.then}")
    if actual.stop != expected.stop:
        parts.append(f"stop mismatch: {actual.stop}")
    return False, "; ".join(parts)


async def _run_eval(live: bool) -> int:
    console = Console()
    items = json.loads(_CORPUS_PATH.read_text(encoding="utf-8"))

    table = Table(title="NIGHT WATCH · COMPILE EVAL", border_style="#FF3E9A", header_style="bold #F6C76B")
    table.add_column("Rule ID", style="bold")
    table.add_column("Source")
    table.add_column("Latency", justify="right")
    table.add_column("Match", justify="center")
    table.add_column("Diff Summary")

    passed = 0
    latencies_ms: list[int] = []
    compiler = RealRuleCompiler(MemoryRuleCache()) if live else None

    for item in items:
        rid = item["id"]
        text = item["text"]
        expected = RuleBody.model_validate(item["expected"])
        t0 = monotonic()

        if not live:
            errs = validate_compiled(text, expected.when, expected.then, expected.stop)
            parsed = parse_outcome(text)
            ok = (len(errs) == 0) and (
                not parsed.confident
                or (parsed.decision, parsed.reason, parsed.freeze, parsed.stop)
                == (expected.then.decision, expected.then.reason, expected.then.freeze, expected.stop)
            )
            src = "offline-check"
            diff = "exact" if ok else "; ".join(errs)
        else:
            assert compiler is not None
            body, src, errs = await compiler._llm.compile_one(text, monotonic() + compiler._budget_s)
            if body is None:
                ok = False
                diff = "; ".join(errs)
            else:
                ok, diff = _body_diff(body, expected)

        lat = int((monotonic() - t0) * 1000)
        latencies_ms.append(lat)
        if ok:
            passed += 1
        mark = "[#3EE6FF]✓[/#3EE6FF]" if ok else "[#FF3E9A]✗[/#FF3E9A]"
        table.add_row(rid, src, f"{lat} ms", mark, diff)

    console.print(table)
    sorted_lat = sorted(latencies_ms)
    p50 = sorted_lat[len(sorted_lat) // 2] if sorted_lat else 0
    p95 = sorted_lat[int(0.95 * (len(sorted_lat) - 1))] if sorted_lat else 0
    console.print(f"[bold #F6C76B]Accuracy {passed}/{len(items)} · p50 {p50} ms · p95 {p95} ms[/bold #F6C76B]")

    target = 19 if live else len(items)
    return 0 if passed >= target else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate Night Watch RuleCompiler accuracy.")
    parser.add_argument("--live", action="store_true", help="Call configured LLM providers with .env keys")
    args = parser.parse_args()
    return asyncio.run(_run_eval(live=args.live))


if __name__ == "__main__":
    sys.exit(main())
