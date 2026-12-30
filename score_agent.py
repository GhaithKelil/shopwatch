"""Run the AI agent on 20 made-up cases and count how often it picks the right next step.

Usage: python score_agent.py            run all cases that have no result yet
       python score_agent.py --limit 3  run only 3 more
       python score_agent.py --fresh    forget old results and start again
"""
import argparse
import json
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from agent import AgentError, investigate
from demo import CASES, load_case

RESULTS = Path("data/agent_results.json")

# What you would get with no AI: always the same next step for each rule
FIXED_ANSWERS = {
    "late_unshipped": "ship_order",
    "payment_not_completed": "message_buyer",
    "missing_tracking": "add_tracking",
    "stuck_in_transit": "message_buyer",
    "buyer_velocity": "review_buyer",
    "refund_spike": "check_refunds",
    "sync_stale": "reconnect_etsy",
}


def run_case(number: int) -> str:
    """Run one case in its own temporary database and return the agent's next step."""
    with tempfile.TemporaryDirectory() as folder:
        db_path = f"{folder}/case.db"
        return investigate(load_case(number, db_path), db_path).action


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=len(CASES))
    parser.add_argument("--fresh", action="store_true")
    options = parser.parse_args()

    results = {} if options.fresh or not RESULTS.exists() else json.loads(RESULTS.read_text(encoding="utf-8"))
    RESULTS.parent.mkdir(exist_ok=True)
    todo = [n for n in range(len(CASES)) if str(n) not in results][: options.limit]

    with ThreadPoolExecutor(max_workers=6) as pool:
        running = {pool.submit(run_case, number): number for number in todo}
        for finished in as_completed(running):
            number = running[finished]
            name, _, expected, _, _ = CASES[number]
            try:
                action = finished.result()
            except AgentError as exc:
                print(f"NONE  {number + 1:2}. {name}: {exc}")
                continue
            results[str(number)] = action
            RESULTS.write_text(json.dumps(results, indent=2), encoding="utf-8")
            mark = "OK   " if action == expected else "WRONG"
            print(f"{mark} {number + 1:2}. {name}: {action} (expected {expected})", flush=True)

    if not results:
        return
    right = sum(results[n] == CASES[int(n)][2] for n in results)
    fixed = sum(FIXED_ANSWERS[CASES[int(n)][1]] == CASES[int(n)][2] for n in results)
    print(f"\nAI agent:      {right} of {len(results)} right")
    print(f"Without an AI: {fixed} of {len(results)} right")


if __name__ == "__main__":
    main()
