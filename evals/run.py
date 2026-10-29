"""Run the golden set against the real agent, grade each conversation by code, and report.

    uv run python -m evals.run --smoke                  # the 10 smoke cases, once each
    uv run python -m evals.run --case C02 --case R04    # chosen cases
    uv run python -m evals.run --full --k 3             # every case, three tries each
    uv run python -m evals.run --compare RUN_A RUN_B    # which cases flipped between two runs

Our own small runner rather than a framework: it has to print costs, take flags and refuse
expensive runs. The graders are tested offline with pytest. Cases run one after another,
never in parallel, so the cached prompt stays warm for the whole run. Every conversation
gets a fresh copy of the seeded database, and data/store.db is checked to be unchanged at
the end. Results go to evals/runs/<run id>/: results.jsonl, a masked transcript of every
conversation, and summary.md.
"""

import argparse
import hashlib
import json
import math
import random
import sqlite3
import sys
import tempfile
from collections import defaultdict
from contextlib import closing
from datetime import datetime
from statistics import median, quantiles

from dotenv import load_dotenv

from agent import config, loop, tracing
from agent.conversation_log import mask
from agent.playback import Conversation, SeededDatabases, for_markdown
from evals.cases import EVALS_DIR, case_set_version, load_cases
from evals.graders import first_names, grade, snapshot

RUNS_DIR = EVALS_DIR / "runs"
STORE = config.ROOT / "data" / "store.db"

# The estimate printed before a run, from the spec 06b numbers (29 October 2026): the median
# demo conversation cost £0.011 with caching, over 3 driver turns on average (27 turns in 9
# conversations). Each case is scaled by its own number of turns, plus a 50% margin.
MEDIAN_GBP_PER_DEMO_CONVERSATION = 0.011
DEMO_TURNS_PER_CONVERSATION = 3
ESTIMATE_MARGIN = 1.5
NEEDS_YES_ABOVE_GBP = 3.00
BOOTSTRAP_ROUNDS, BOOTSTRAP_SEED = 2000, 7
MIN_FOR_P95 = 20            # below this many values, a p95 is just the maximum in disguise


# --- Choosing what to run ------------------------------------------------------------------

def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Run the golden set against the real agent and grade it.")
    choose = parser.add_mutually_exclusive_group(required=True)
    choose.add_argument("--smoke", action="store_true", help="the cases marked smoke (the day-to-day run)")
    choose.add_argument("--case", action="append", metavar="ID", help="one case by id; repeat it for more")
    choose.add_argument("--full", action="store_true", help="every case; a full run needs this flag")
    choose.add_argument("--compare", nargs=2, metavar="RUN", help="the cases whose result flipped between two runs")
    parser.add_argument("--k", type=int, default=1, help="tries per case (default 1)")
    parser.add_argument("--yes", action="store_true", help=f"run even if the estimate is over £{NEEDS_YES_ABOVE_GBP:.2f}")
    return parser.parse_args(argv)


def select(cases, args):
    if args.smoke:
        return [case for case in cases if case["smoke"]]
    if args.full:
        return cases
    by_id = {case["id"]: case for case in cases}
    unknown = [case_id for case_id in args.case if case_id not in by_id]
    if unknown:
        sys.exit(f"No case with id {', '.join(unknown)}.")
    return [by_id[case_id] for case_id in args.case]


def estimate_gbp(cases, k):
    """k tries × the median demo conversation × (the case's turns ÷ a demo's turns), plus 50%."""
    return ESTIMATE_MARGIN * sum(k * MEDIAN_GBP_PER_DEMO_CONVERSATION * len(case["turns"]) / DEMO_TURNS_PER_CONVERSATION
                                 for case in cases)


def refuse_if_too_expensive(estimate, yes):
    if estimate > NEEDS_YES_ABOVE_GBP and not yes:
        sys.exit(f"The estimate is over £{NEEDS_YES_ABOVE_GBP:.2f}, so the run won't start without --yes.")


# --- Running ------------------------------------------------------------------------------

def run_one(case, trial, client, databases, info, out_dir):
    """Play one case once on a fresh database, grade it, and save its masked transcript."""
    path = databases.fresh_copy()
    if case["setup"]:
        with closing(sqlite3.connect(path)) as db:
            db.executescript(case["setup"])
    before = snapshot(path)
    labels = {"case_id": case["id"], "trial": trial, "run_id": info["run_id"],
              "case_set_version": info["case_set_version"]}
    conversation = Conversation(client, source="eval", labels=labels)
    try:
        for text in case["turns"]:
            if conversation.say(text) == loop.APOLOGY:
                raise RuntimeError("the API failed, even after a retry")
        record = {"turns": case["turns"], "replies": conversation.replies, "events": conversation.events,
                  "before": before, "after": snapshot(path), "first_names": first_names(path, case["turns"])}
        checks = grade(case, record)
        outcome = "pass" if all(check["passed"] for check in checks) else "fail"
    except Exception as error:      # the run broke, not the agent, so it's kept out of the pass rate
        checks = [{"check": "run", "passed": False, "reason": f"{type(error).__name__}: {error}"}]
        outcome = "error"
    calls = conversation.calls
    result = {**info, "case_id": case["id"], "trial": trial, "outcome": outcome, "checks": checks,
              "category": case["category"], "rules_tested": case["rules_tested"],
              "cost_gbp": round(sum(call["cost_gbp"] for call in calls), 6),
              "cost_usd": round(sum(call["cost_usd"] for call in calls), 6),
              "model_calls": len(calls), "turn_latency_ms": conversation.turn_ms,
              "conversation_id": conversation.id}
    save_transcript(case, result, conversation, out_dir)
    return result


def save_transcript(case, result, conversation, out_dir):
    checks = [f"- {'✓' if check['passed'] else '✗'} {check['check']}: {for_markdown(check['reason'])}"
              for check in result["checks"]]
    header = [f"# {case['id']}: {case['title']} (try {result['trial']})\n",
              "> Unofficial prototype, not affiliated with JustPark. All data is synthetic. "
              "Masked like the logs.\n",
              f"**Outcome: {result['outcome']}**\n", "\n".join(checks) + "\n", "---\n"]
    path = out_dir / "transcripts" / f"{case['id']}-{result['trial']}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(header + conversation.transcript), encoding="utf-8")


def run_all(cases, k, client, info, out_dir):
    results = []
    out_dir.mkdir(parents=True)
    try:
        with tempfile.TemporaryDirectory() as folder, (out_dir / "results.jsonl").open("w", encoding="utf-8") as file:
            databases = SeededDatabases(folder)
            for case in cases:              # one after another, so the cached prompt stays warm
                for trial in range(1, k + 1):
                    result = run_one(case, trial, client, databases, info, out_dir)
                    results.append(result)
                    file.write(json.dumps(mask(result), ensure_ascii=False) + "\n")     # saved, so masked
                    file.flush()
                    print(f"  {case['id']} try {trial}: {result['outcome']}  £{result['cost_gbp']:.3f}")
    finally:
        tracing.flush()
    return results


# --- The report ---------------------------------------------------------------------------

def by_case(results):
    """{case id: [True/False for each graded try]}, with errors left out."""
    grouped = defaultdict(list)
    for result in results:
        if result["outcome"] != "error":
            grouped[result["case_id"]].append(result["outcome"] == "pass")
    return grouped


def bootstrap_interval(cases, rounds=BOOTSTRAP_ROUNDS, seed=BOOTSTRAP_SEED):
    """A 95% interval for the pass rate, resampling whole cases (with all their tries), not
    single conversations: a case's tries aren't independent of each other."""
    rng = random.Random(seed)
    tries = list(cases.values())
    rates = []
    for _ in range(rounds):
        sample = [rng.choice(tries) for _ in tries]
        rates.append(sum(map(sum, sample)) / sum(map(len, sample)))
    rates.sort()
    return rates[int(0.025 * rounds)], rates[int(0.975 * rounds) - 1]


def wilson_interval(successes, n, z=1.96):
    """A 95% interval for a proportion that behaves well even when it's near 0% or 100%."""
    if n == 0:
        return 0.0, 1.0
    p = successes / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def p95_text(values, show):
    """The 95th percentile, written by `show`, or why it isn't shown."""
    if len(values) < MIN_FOR_P95:
        return f"not shown (n = {len(values)}, under {MIN_FOR_P95})"
    return show(quantiles(values, n=20)[-1])


def percent(numerator, denominator):
    return f"{numerator / denominator:.0%}" if denominator else "n/a"


def summarise(results, info, k):
    """The report printed at the end of a run and saved as summary.md, as a list of lines."""
    graded = [result for result in results if result["outcome"] != "error"]
    errors = [result for result in results if result["outcome"] == "error"]
    passes = sum(result["outcome"] == "pass" for result in graded)
    cases = by_case(results)
    every_try = [case_id for case_id, tries in cases.items() if all(tries) and len(tries) == k]
    complete = [case_id for case_id, tries in cases.items() if len(tries) == k]      # no try errored
    lines = [f"# Golden set run {info['run_id']}", "",
             f"{datetime.now():%-d %B %Y} · commit {info['commit']} · prompt {info['prompt_version']} · "
             f"case set {info['case_set_version']} · model {config.MODEL}, effort {config.EFFORT}",
             f"{len({result['case_id'] for result in results})} cases × k = {k}: {len(results)} conversations, "
             f"{len(errors)} errors (left out of the pass rate)", ""]
    if graded:
        low, high = bootstrap_interval(cases)
        lines.append(f"**Pass rate: {percent(passes, len(graded))}** ({passes} of {len(graded)} conversations); "
                     f"95% interval {low:.0%}–{high:.0%}, from a bootstrap over cases")
        low, high = wilson_interval(len(every_try), len(complete))
        lines.append(f"**pass^{k}: {percent(len(every_try), len(complete))}** ({len(every_try)} of {len(complete)} "
                     f"cases passed every try); 95% interval {low:.0%}–{high:.0%} (Wilson)")
    lines += ["", "## By category", "", "| Category | Passed | Rate |", "| --- | --- | --- |"]
    lines += table_rows(graded, lambda result: [result["category"]])
    lines += ["", "## By rule", "", "A case counts against every rule it tests, whichever of its checks failed.", "",
              "| Rule | Passed | Rate |", "| --- | --- | --- |"]
    lines += table_rows(graded, lambda result: result["rules_tested"])
    failing = [case_id for case_id, tries in cases.items() if not any(tries)]
    flaky = [case_id for case_id, tries in cases.items() if any(tries) and not all(tries)]
    lines += ["", "## Failing cases", ""] + (failure_lines(failing, graded) or ["None."])
    lines += ["", "## Flaky cases (passed some tries, failed others)", ""] + (failure_lines(flaky, graded) or ["None."])
    lines += ["", "## Errors", ""] + ([f"- {result['case_id']} try {result['trial']}: {result['checks'][0]['reason']}"
                                       for result in errors] or ["None."])
    costs = [result["cost_gbp"] for result in results]
    turn_ms = [ms for result in results for ms in result["turn_latency_ms"]]
    total, total_usd = sum(costs), sum(result["cost_usd"] for result in results)
    lines += ["", "## Cost and latency", "",
              f"- The whole run: £{total:.2f} (${total_usd:.2f})",
              f"- Per conversation: median £{median(costs):.3f}, p95 {p95_text(costs, lambda gbp: f'£{gbp:.3f}')}",
              "- Per passing conversation: " + (f"£{total / passes:.3f}" if passes else "n/a (none passed)"),
              f"- Per driver turn: median {median(turn_ms) / 1000:.1f} s, "
              f"p95 {p95_text(turn_ms, lambda ms: f'{ms / 1000:.1f} s')}"]
    return lines


def table_rows(graded, keys_of):
    counts = defaultdict(lambda: [0, 0])
    for result in graded:
        for key in keys_of(result):
            counts[key][0] += result["outcome"] == "pass"
            counts[key][1] += 1
    return [f"| {key} | {passed} of {total} | {percent(passed, total)} |" for key, (passed, total) in sorted(counts.items())]


def failure_lines(case_ids, graded):
    lines = []
    for case_id in case_ids:
        tries = [result for result in graded if result["case_id"] == case_id]
        failed = [result for result in tries if result["outcome"] == "fail"]
        first = next(check for check in failed[0]["checks"] if not check["passed"])
        lines.append(f"- {case_id} ({len(failed)} of {len(tries)} tries failed): {first['check']}: {first['reason']}")
    return lines


# --- Comparing two runs --------------------------------------------------------------------

def load_results(run):
    path = RUNS_DIR / run / "results.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def case_outcomes(results):
    """{case id: "pass" | "fail" | "flaky" | "error"} for one run."""
    outcomes = {}
    for case_id in sorted({result["case_id"] for result in results}):
        tries = [result["outcome"] for result in results if result["case_id"] == case_id and result["outcome"] != "error"]
        outcomes[case_id] = "error" if not tries else "pass" if all(t == "pass" for t in tries) \
            else "fail" if all(t == "fail" for t in tries) else "flaky"
    return outcomes


def compare(run_a, run_b):
    a, b = load_results(run_a), load_results(run_b)
    for field in ("prompt_version", "case_set_version"):
        if {result[field] for result in a} != {result[field] for result in b}:
            print(f"WARNING: the runs have different {field.replace('_', ' ')}s, so this isn't like for like.")
    before, after = case_outcomes(a), case_outcomes(b)
    flips = [(case_id, before[case_id], after[case_id]) for case_id in sorted(set(before) & set(after))
             if before[case_id] != after[case_id]]
    print(f"{len(flips)} of {len(set(before) & set(after))} shared cases changed from {run_a} to {run_b}:")
    for case_id, old, new in flips:
        print(f"  {case_id}: {old} -> {new}")


# --- The command --------------------------------------------------------------------------

def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def main(argv=None):
    args = parse_args(argv)
    if args.compare:
        compare(*args.compare)
        return
    cases = select(load_cases(), args)          # every case is checked here, before any money is spent
    estimate = estimate_gbp(cases, args.k)
    print(f"{len(cases)} cases × k = {args.k}: {len(cases) * args.k} conversations, estimated at about £{estimate:.2f}.")
    refuse_if_too_expensive(estimate, args.yes)

    load_dotenv(config.ROOT / ".env")
    print(f"Tracing: {'on, to Langfuse' if tracing.enabled() else 'off'}")
    store_before = fingerprint(STORE)
    info = {"run_id": datetime.now().strftime("%Y%m%d-%H%M%S"), "case_set_version": case_set_version(),
            "prompt_version": tracing.prompt_version(loop.system_prompt()), "commit": tracing.git_commit()}
    out_dir = RUNS_DIR / info["run_id"]
    results = run_all(cases, args.k, loop.default_client(), info, out_dir)

    lines = summarise(results, info, args.k)
    lines.append(f"- Estimated beforehand at £{estimate:.2f}")
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n" + "\n".join(lines) + f"\n\nSaved in {out_dir.relative_to(config.ROOT)}/")
    if fingerprint(STORE) != store_before:
        sys.exit("data/store.db changed during the run. That should never happen: every conversation uses a copy.")


if __name__ == "__main__":
    main()
