import argparse
import asyncio
import copy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import time
from typing import Any

import httpx
from rich.columns import Columns
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

console = Console()


def _strict_eq(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    return type(a) is type(b) and a == b


def _compare_delivery(expected_status: int, expected_body: dict[str, Any], actual_status: int, actual_body: Any) -> tuple[int, int, list[str]]:
    checks = 0
    passed = 0
    diffs: list[str] = []

    checks += 1
    if actual_status == expected_status:
        passed += 1
    else:
        diffs.append(f"status: expected {expected_status}, got {actual_status}")

    if not isinstance(actual_body, dict):
        diffs.append(f"body: expected JSON object, got {type(actual_body).__name__}")
        return checks + 1, passed, diffs

    if expected_status != 200:
        checks += 1
        if actual_body.get("error") == expected_body.get("error"):
            passed += 1
        else:
            diffs.append(f"error: expected {expected_body.get('error')}, got {actual_body.get('error')}")
        return checks, passed, diffs

    for field in ("decision", "reason_codes", "matched_rules", "actions"):
        checks += 1
        if actual_body.get(field) == expected_body.get(field):
            passed += 1
        else:
            diffs.append(f"{field}: expected {expected_body.get(field)!r}, got {actual_body.get(field)!r}")

    if "balance_after" in expected_body and expected_body["balance_after"] is not None:
        checks += 1
        if _strict_eq(actual_body.get("balance_after"), expected_body["balance_after"]):
            passed += 1
        else:
            diffs.append(f"balance_after: expected {expected_body['balance_after']!r}, got {actual_body.get('balance_after')!r}")

    if "facts" in expected_body and isinstance(expected_body["facts"], dict):
        actual_facts = actual_body.get("facts")
        for k, exp_v in expected_body["facts"].items():
            checks += 1
            if isinstance(actual_facts, dict) and k in actual_facts and _strict_eq(actual_facts[k], exp_v):
                passed += 1
            else:
                got_v = actual_facts.get(k, "<MISSING>") if isinstance(actual_facts, dict) else "<NO_FACTS>"
                diffs.append(f"facts[{k}]: expected {exp_v!r}, got {got_v!r}")

    return checks, passed, diffs


def _apply_suffix(delivery: dict[str, Any], suffix: str | None) -> dict[str, Any]:
    if not suffix or "event" not in delivery:
        return delivery
    clone = copy.deepcopy(delivery)
    sid = clone["event"].get("session_id")
    if isinstance(sid, str):
        clone["event"]["session_id"] = f"{sid}-{suffix}"
    return clone


async def _send_one(client: httpx.AsyncClient, base_url: str, delivery: dict[str, Any]) -> dict[str, Any]:
    sleep_ms = delivery.get("sleep_before_ms")
    if isinstance(sleep_ms, int) and sleep_ms > 0:
        await asyncio.sleep(sleep_ms / 1000.0)

    if "raw_body" in delivery:
        payload_bytes = delivery["raw_body"].encode("utf-8")
        ev_seq: Any = "-"
        ev_type = "RAW"
    else:
        ev = delivery["event"]
        payload_bytes = json.dumps(ev, ensure_ascii=False).encode("utf-8")
        ev_seq = ev.get("seq", "-")
        ev_type = ev.get("type", "?")

    t0 = time.perf_counter()
    try:
        resp = await client.post(
            f"{base_url.rstrip('/')}/decide",
            content=payload_bytes,
            headers={"Content-Type": "application/json"},
        )
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        try:
            actual_body = resp.json()
        except Exception:
            actual_body = resp.text
        actual_status = resp.status_code
    except Exception as exc:
        latency_ms = round((time.perf_counter() - t0) * 1000, 1)
        actual_status = 0
        actual_body = {"error": f"CLIENT_EXC:{exc}"}

    exp_status = delivery["status"]
    exp_body = delivery["body"]
    checks, passed, diffs = _compare_delivery(exp_status, exp_body, actual_status, actual_body)

    return {
        "seq": ev_seq,
        "type": ev_type,
        "wave": delivery.get("wave", "seq"),
        "expected_status": exp_status,
        "actual_status": actual_status,
        "expected_body": exp_body,
        "actual_body": actual_body,
        "decision": actual_body.get("decision", actual_body.get("error", "-")) if isinstance(actual_body, dict) else "-",
        "latency_ms": latency_ms,
        "checks": checks,
        "passed": passed,
        "diffs": diffs,
    }


async def _replay_night(client: httpx.AsyncClient, base_url: str, night_path: Path, suffix: str | None) -> dict[str, Any]:
    data = json.loads(night_path.read_text(encoding="utf-8"))
    night_name = data.get("night", night_path.stem)
    waves = data.get("waves", [])
    deliveries = [_apply_suffix(d, suffix) for d in data.get("deliveries", [])]

    results: list[dict[str, Any]] = []
    idx = 0
    while idx < len(deliveries):
        d = deliveries[idx]
        if d.get("wave") == "ooo":
            block_id = d.get("block", 0)
            block_items: list[dict[str, Any]] = []
            while idx < len(deliveries) and deliveries[idx].get("wave") == "ooo" and deliveries[idx].get("block", 0) == block_id:
                block_items.append(deliveries[idx])
                idx += 1

            if isinstance(block_id, int) and 0 <= block_id < len(waves) and "order" in waves[block_id]:
                order = waves[block_id]["order"]
                pos_map = {seq_val: pos for pos, seq_val in enumerate(order)}
                block_items.sort(key=lambda item: pos_map.get(item.get("event", {}).get("seq"), 999999))

            tasks: list[asyncio.Task[dict[str, Any]]] = []
            for pos, item in enumerate(block_items):
                if pos > 0:
                    await asyncio.sleep(0.05)
                tasks.append(asyncio.create_task(_send_one(client, base_url, item)))
            block_res = await asyncio.gather(*tasks)
            results.extend(block_res)
        else:
            results.append(await _send_one(client, base_url, d))
            idx += 1

    total_checks = sum(r["checks"] for r in results)
    total_passed = sum(r["passed"] for r in results)
    return {
        "night": night_name,
        "file": str(night_path),
        "checks": total_checks,
        "passed": total_passed,
        "results": results,
    }


async def _save_to_supabase(night_reports: list[dict[str, Any]], base_url: str) -> None:
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not key:
        console.print("[#FF8A3D]--save-supabase skipped: SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY not set.[/]")
        return
    endpoint = f"{url.rstrip('/')}/rest/v1/nw_replay_runs"
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }
    async with httpx.AsyncClient(timeout=5.0) as sb_client:
        for nr in night_reports:
            row = {
                "night": nr["night"],
                "base_url": base_url,
                "checks": nr["checks"],
                "passed": nr["passed"],
                "report": nr,
            }
            r = await sb_client.post(endpoint, headers=headers, json=row)
            if r.status_code >= 300:
                console.print(f"[#FF3E9A]Supabase save failed for {nr['night']}: {r.status_code} {r.text}[/]")


def _print_report(night_reports: list[dict[str, Any]]) -> tuple[int, int]:
    console.print(
        Panel.fit(
            "[bold #F6C76B]NIGHT WATCH · REPLAY[/bold #F6C76B]",
            border_style="#FF3E9A",
        )
    )

    all_latencies: list[float] = []
    grand_checks = 0
    grand_passed = 0

    for nr in night_reports:
        table = Table(title=f"Night {nr['night']}", border_style="#FF3E9A", header_style="bold #F6C76B")
        table.add_column("seq", justify="right")
        table.add_column("type")
        table.add_column("wave")
        table.add_column("status", justify="right")
        table.add_column("decision")
        table.add_column("latency ms", justify="right")
        table.add_column("result", justify="center")

        for r in nr["results"]:
            all_latencies.append(r["latency_ms"])
            ok = not r["diffs"]
            res_str = "[bold #3EE6FF]✓[/]" if ok else "[bold #FF3E9A]✗[/]"
            table.add_row(
                str(r["seq"]),
                str(r["type"]),
                str(r["wave"]),
                str(r["actual_status"]),
                str(r["decision"]),
                f"{r['latency_ms']:.1f}",
                res_str,
            )

        console.print(table)
        for r in nr["results"]:
            if r["diffs"]:
                exp_panel = Panel(
                    json.dumps(r["expected_body"], indent=2, ensure_ascii=False),
                    title=f"Expected (seq {r['seq']} · {r['expected_status']})",
                    border_style="#3EE6FF",
                )
                act_panel = Panel(
                    json.dumps(r["actual_body"], indent=2, ensure_ascii=False),
                    title=f"Actual (seq {r['seq']} · {r['actual_status']})",
                    border_style="#FF3E9A",
                )
                console.print(Columns([exp_panel, act_panel]))
                for d in r["diffs"]:
                    console.print(f"  [#FF3E9A]• {d}[/]")

        grand_checks += nr["checks"]
        grand_passed += nr["passed"]

    pct = (grand_passed * 100.0 / grand_checks) if grand_checks else 100.0
    if all_latencies:
        sorted_lat = sorted(all_latencies)
        p95_idx = min(len(sorted_lat) - 1, max(0, int(0.95 * (len(sorted_lat) - 1))))
        p95 = sorted_lat[p95_idx]
    else:
        p95 = 0.0

    color = "#3EE6FF" if grand_passed == grand_checks else "#FF3E9A"
    console.print(
        f"\n[bold {color}]checks passed {grand_passed}/{grand_checks} ({pct:.1f}%) · p95 latency {p95:.1f} ms[/]"
    )
    return grand_passed, grand_checks


async def _main_async(args: argparse.Namespace) -> int:
    root = Path(__file__).resolve().parents[1]
    nights: list[Path] = []
    if args.all:
        nights.append(root / "fixtures" / "night0.json")
        nights.extend(sorted((root / "tools" / "scenarios").glob("*.json")))
    if args.night:
        nights.extend(Path(p) for p in args.night)
    if not nights:
        nights.append(root / "fixtures" / "night0.json")

    suffix: str | None = None
    if args.session_suffix:
        suffix = secrets.token_hex(3) if args.session_suffix == "RANDOM" else args.session_suffix

    reports: list[dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=10.0) as client:
        for night_path in nights:
            reports.append(await _replay_night(client, args.base_url, night_path, suffix))

    passed, checks = _print_report(reports)

    out_dir = root / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    ts_slug = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_file = out_dir / f"replay-{ts_slug}.json"
    out_file.write_text(
        json.dumps({"base_url": args.base_url, "passed": passed, "checks": checks, "nights": reports}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    if args.save_supabase:
        await _save_to_supabase(reports, args.base_url)

    return 0 if passed == checks else 1


def main() -> None:
    parser = argparse.ArgumentParser(description="Night Watch replay harness")
    parser.add_argument("--base-url", required=True, help="Target service base URL")
    parser.add_argument("--night", action="append", help="Path to a night JSON file (repeatable)")
    parser.add_argument("--all", action="store_true", help="Replay Night 0 and all scenario nights")
    parser.add_argument("--session-suffix", default=None, help="Suffix appended to session_id (use RANDOM for random hex)")
    parser.add_argument("--save-supabase", action="store_true", help="Persist replay summary into Supabase nw_replay_runs")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(_main_async(args)))


if __name__ == "__main__":
    main()
