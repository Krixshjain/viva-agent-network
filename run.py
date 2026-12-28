"""Run Viva from the command line.

    python run.py serve                 the live dashboard at http://localhost:8000
    python run.py demo                  three agents make one worksheet, printed as text
    python run.py attack impersonation  one attack on a fresh network (also: fake_reviews, bad_work, all)

Add --offline to any of them to ignore the AI model in .env. Attacks always run offline so that
their results repeat.
"""

import argparse
import sys

from attacks import bad_work, fake_reviews, impersonation
from viva.hub import Hub
from viva.world import World

ATTACKS = {"impersonation": impersonation.run, "fake_reviews": fake_reviews.run, "bad_work": bad_work.run}
BRIEF = "Class 7 worksheet with 6 questions on percentages and simple interest"


def show_log(hub: Hub) -> None:
    for entry in hub.ledger.entries:
        if entry["text"]:
            print(f"{entry['n']:>4}  {entry['text']}")
            if entry["why"]:
                print(f"      {entry['why']}")


def demo(brief: str, offline: bool) -> None:
    hub = Hub()
    world = World(hub, offline)
    print(f"Agents think with: {world.brain.label}\n")
    world.add_honest_agents()
    job_id = world.run_task(brief)
    show_log(hub)
    job = hub.jobs.get(job_id)
    if not job or job.state != "awaiting_approval":
        print("\nThe task did not finish. The log above says why.")
        return
    print(f"\n{job.result['title']}\n")
    for i, q in enumerate(job.result["questions"], 1):
        print(f"{i}. {q['text']}\n   Answer: {q['answer']:g}")
    print("\nReputation: " + ", ".join(f"{a.name} {hub.score(a.id)}" for a in hub.agents.values()))


def attack(names: list[str]) -> None:
    for name in names:
        world = World(Hub())
        world.add_honest_agents()
        print(f"\n=== {name.replace('_', ' ').capitalize()} ===")
        for result in ATTACKS[name](world):
            print(f"\n[{result.outcome.upper()}] {result.title}")
            print(f"  Tried:      {result.tried}")
            print(f"  Response:   {result.response}")
            if result.before is not None:
                print(f"  Reputation: {result.agent} {result.before} -> {result.after}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["serve", "demo", "attack"])
    parser.add_argument("name", nargs="?", help="for attack: impersonation, fake_reviews, bad_work or all")
    parser.add_argument("--brief", default=BRIEF, help="for demo: what the teacher asks for")
    parser.add_argument("--offline", action="store_true", help="ignore the AI model and use built-in rules")
    parser.add_argument("--open", action="store_true", help="for serve: open the dashboard in your browser")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # so the rupee sign prints on Windows
    if args.command == "demo":
        demo(args.brief, args.offline)
    elif args.command == "attack":
        if args.name not in (*ATTACKS, "all"):
            parser.error("choose an attack: impersonation, fake_reviews, bad_work or all")
        attack(list(ATTACKS) if args.name == "all" else [args.name])
    else:
        from viva.server import serve

        serve(args.port, args.offline, ATTACKS, args.open)


if __name__ == "__main__":
    main()
