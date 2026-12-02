"""Score the ordering agent on the scripted calls.

    python -m orderline.evaluate --engine scripted          # the fixtures' own agent actions (CI)
    python -m orderline.evaluate --engine scripted --lang de   # the 38 German evaluation calls (de, en, es or all)
    python -m orderline.evaluate --engine ollama --model qwen3.5:4b --runs 3

Only the caller's words are given to the model; its cart, outcome and read-back are checked against each fixture's
`expect`. Writes a Markdown report when --report is given. Exits 1 if any scripted call fails, so CI catches a broken
cart rule; model runs report their pass rate instead.
"""

from __future__ import annotations

import argparse
import asyncio
import statistics
import sys
import time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .board import percentile
from .engines.scripted import replay
from .fixtures import evaluation_set, load_fixtures, score
from .menu import load_menu
from .session import CallSession
from .store import Store


def lunchtime(menu, fixture=None):
    """Evaluation calls happen on a fixed Tuesday at lunch (or when the fixture says), so the opening hours never
    depend on when it is run."""
    tz = ZoneInfo(menu.restaurant.timezone)
    default = datetime(2026, 12, 1, 12, 45, tzinfo=tz)
    moment = datetime.fromisoformat(fixture.now).replace(tzinfo=tz) if fixture and fixture.now else default
    return lambda: moment


def run_scripted(fixtures, menu) -> list[dict]:
    results = []
    for fixture in fixtures:
        session = CallSession(store=Store(":memory:"), menu=menu, channel="simulated", engine="scripted",
                              phone=fixture.phone, now=lunchtime(menu, fixture))
        asyncio.run(replay(session, fixture, pace=0))
        results.append(score(fixture, session) | {"model_ms": []})
    return results


def run_ollama(fixtures, menu, *, model: str, url: str, runs: int, verbose: bool) -> list[dict]:
    from .engines.ollama_text import OllamaTextAgent

    results = []
    for run in range(runs):
        for fixture in fixtures:
            session = CallSession(store=Store(":memory:"), menu=menu, channel="simulated", engine="ollama-text",
                                  phone=fixture.phone, now=lunchtime(menu, fixture))
            agent = OllamaTextAgent(session, model=model, url=url)
            agent.greet()
            timings = []
            for index, turn in enumerate(fixture.turns):
                # As speech recognition would, report the language the caller answered the greeting in.
                said, timing = agent.reply(turn["caller"], fixture.language if index == 0 else None)
                timings.append(timing["model_ms"])
                if verbose:
                    print(f"  caller: {turn['caller']}\n  agent:  {said}  [{timing['model_ms']} ms]")
                if session.stage in ("confirmed", "staff"):
                    break
            # The scripted caller can't react to the agent's wording. If the script ran out while the agent was still
            # waiting for a yes to its read-back, the caller gives one closing yes (with their name) and nothing more.
            if session.stage == "read_back":
                name = next((args.get("customer_name") for turn in fixture.turns
                             for tool, args in (turn.get("agent") or {}).get("tools", [])
                             if tool == "confirm_order"), "Alex")
                closing = {"es": f"Sí, correcto. A nombre de {name}.", "de": f"Ja, stimmt. Auf den Namen {name}."
                           }.get(session.language, f"Yes, that's right. It's for {name}.")
                said, timing = agent.reply(closing)
                timings.append(timing["model_ms"])
                if verbose:
                    print(f"  caller: {closing}\n  agent:  {said}  [{timing['model_ms']} ms]")
            session.end()
            result = score(fixture, session) | {"model_ms": timings, "run": run + 1}
            results.append(result)
            mark = "pass" if result["passed"] else "FAIL " + ", ".join(k for k, v in result["checks"].items() if not v)
            print(f"run {run + 1} {fixture.id:34} {mark}", flush=True)
    return results


def report(results: list[dict], *, engine: str, model: str | None) -> str:
    passed = sum(r["passed"] for r in results)
    by_check: dict[str, list[bool]] = {}
    for r in results:
        for check, ok in r["checks"].items():
            by_check.setdefault(check, []).append(ok)
    times = [ms for r in results for ms in r["model_ms"]]
    lines = [
        f"# Evaluation: {engine}{f' ({model})' if model else ''}",
        "",
        f"{date.today().isoformat()}. {len(results)} calls from `fixtures/calls`, scored on the final cart, the outcome, "
        "the subtotal, and whether the order sent was exactly the cart that was read back.",
        "",
        f"**{passed} of {len(results)} calls passed every check.**",
        "",
        f"**Wrong confirmed orders: {sum(r.get('wrong_confirmed', False) for r in results)}.**",
        "",
        "| Check | Passed |",
        "|---|---|",
        *[f"| {check} | {sum(oks)} of {len(oks)} |" for check, oks in by_check.items()],
    ]
    if times:
        lines += ["", f"Model time per reply (text only, no audio): median {round(statistics.median(times))} ms, "
                      f"95th percentile {round(percentile(times, 95))} ms, over {len(times)} replies."]
    failures = [r for r in results if not r["passed"]]
    if failures:
        lines += ["", "## Calls that failed", ""]
        for r in failures:
            failed = ", ".join(k for k, v in r["checks"].items() if not v)
            lines.append(f"- `{r['fixture']}`{f' (run {r['run']})' if 'run' in r else ''}: {failed}. "
                         f"Cart {r['cart']}, expected {r['expected']}.")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--engine", choices=("scripted", "ollama"), default="scripted")
    parser.add_argument("--model", default="qwen3.5:4b")
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--lang", choices=("de", "en", "es", "all"),
                        help="score the evaluation set for this language (evaluation/<lang>) instead of fixtures/calls")
    parser.add_argument("--only", help="run only fixtures whose id contains this text")
    parser.add_argument("--report", type=Path, help="write a Markdown report here")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    menu = load_menu()
    chosen = evaluation_set(args.lang) if args.lang else load_fixtures()
    fixtures = [f for f in chosen if not args.only or args.only in f.id]
    started = time.perf_counter()
    if args.engine == "scripted":
        results = run_scripted(fixtures, menu)
    else:
        results = run_ollama(fixtures, menu, model=args.model, url=args.url, runs=args.runs, verbose=args.verbose)
    text = report(results, engine=args.engine, model=args.model if args.engine != "scripted" else None)
    print(text)
    print(f"({time.perf_counter() - started:.0f} s)")
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text, encoding="utf-8")
    if args.engine == "scripted":
        return 0 if all(r["passed"] for r in results) and not any(r["wrong_confirmed"] for r in results) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
