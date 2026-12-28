"""The agents. Each one holds its own keys, talks only through signed messages, and decides for itself."""

import time
from collections.abc import Callable

from .brains import BrainError
from .identity import Keys, agent_id, make_card, make_envelope
from .questions import TOPICS

Send = Callable[[dict], dict]
ALL_TOPICS = list(TOPICS)


class Stopped(Exception):
    """The network refused a message because a person stopped this agent or the whole network."""


class NotAccepted(Exception):
    """The network refused a message for any other reason."""


class Agent:
    def __init__(
        self,
        name: str,
        owner: str,
        owner_keys: Keys,
        skills: dict,
        brain,
        send: Send,
        hire: bool = False,
        only: list[str] | None = None,
        max_open_jobs: int = 3,
    ):
        self.keys = Keys()
        self.id = agent_id(self.keys.public)
        self.name, self.owner, self.brain, self.send = name, owner, brain, send
        self.busy = False
        self.wait_a_moment = lambda: None  # the world replaces this so other agents get a turn
        allowed = {"skills": only or list(skills), "hire": hire, "max_open_jobs": max_open_jobs}
        self.card = make_card(name, self.keys.public, owner, owner_keys, skills, allowed)

    def tell(self, kind: str, body: dict, why: str = "") -> dict:
        reply = self.send(make_envelope(self.keys, self.id, kind, body, why))
        if reply.get("ok"):
            return reply
        if reply.get("error") in ("stopped", "halted"):
            raise Stopped(reply["detail"])
        raise NotAccepted(f"{reply.get('error')}: {reply.get('detail')}")

    def join(self) -> None:
        self.tell("join", self.card, "I want to work here.")

    def take_turn(self) -> bool:
        """Do any waiting jobs. Returns True if there was something to do."""
        if self.busy:
            return False
        self.busy = True
        try:
            jobs = self.tell("inbox", {})["jobs"]
            for job in jobs:
                self._do(job)
            return bool(jobs)
        except (Stopped, NotAccepted):
            return False
        finally:
            self.busy = False

    def _do(self, job: dict) -> None:
        self.tell("accept", {"job": job["id"]})
        try:
            output, why = getattr(self, job["skill"])(job["input"])
        except Stopped:
            raise
        except BrainError as problem:
            self.tell("decline", {"job": job["id"]}, f"I could not do this well: {problem}.")
            return
        except Exception as problem:  # one confused agent must not take the others down with it
            self.tell("decline", {"job": job["id"]}, f"Something went wrong while I worked ({type(problem).__name__}).")
            return
        self.tell("deliver", {"job": job["id"], "output": output}, why)


class Writer(Agent):
    def write_questions(self, work: dict) -> tuple[dict, str]:
        made = self.brain.write(work["topics"], work["grade"])
        listing = ", ".join(f"{n} on {t.replace('_', ' ')}" for t, n in work["topics"].items())
        return {"questions": made}, f"I wrote {listing} for class {work['grade']} and worked out each answer."


class Solver(Agent):
    def solve_questions(self, work: dict) -> tuple[dict, str]:
        asked = work["questions"]
        solved = self.brain.solve([q["text"] for q in asked], work["topics"])
        answers = [{"n": q["n"], **s} for q, s in zip(asked, solved)]
        return {"answers": answers}, f"I solved all {len(asked)} from the text alone. I was not shown any answers."


class Lead(Agent):
    """Turns a teacher's brief into a finished worksheet by finding and hiring other agents."""

    MAX_ROUNDS = 5

    def plan_worksheet(self, work: dict) -> tuple[dict, str]:
        if "briefs" in work:
            return {"plans": [self.brain.plan(b) for b in work["briefs"]]}, "I planned each practice brief."
        return self._run(work["brief"])

    def _run(self, brief: str) -> tuple[dict, str]:
        plan = self.brain.plan(brief)
        wanted, grade = plan["topics"], plan["grade"]
        accepted: list[dict] = []
        avoid: set[str] = set()  # agents that let this task down
        for _ in range(self.MAX_ROUNDS):
            missing = {t: n - sum(q["topic"] == t for q in accepted) for t, n in wanted.items()}
            missing = {t: n for t, n in missing.items() if n > 0}
            if not missing:
                break
            writer = self._choose("write_questions", missing, avoid)
            if not writer:
                break
            written, state, _ = self._hire(writer, "write_questions", {"topics": missing, "grade": grade})
            if state != "delivered":
                avoid.add(writer["id"])
                continue
            result = self._get_checked(written, writer, missing)
            if result is None:
                break
            accepted += result["verified"]
            asked, passed = sum(missing.values()), len(result["verified"])
            self._review(written, 1 + round(4 * passed / asked), f"{passed} of {asked} questions were usable.")
            if passed < asked / 2:
                avoid.add(writer["id"])
        total = sum(wanted.values())
        if not accepted:
            raise BrainError("no writer and solver on the network could complete it")
        short = "" if len(accepted) == total else f" I could only get {len(accepted)} of {total} questions verified."
        title = f"Class {grade}: " + ", ".join(t.replace("_", " ") for t in wanted)
        order = sorted(accepted, key=lambda q: list(wanted).index(q["topic"]))
        return (
            {"title": title, "note": short.strip(), "questions": [q["id"] for q in order]},
            "Every question here was solved blind by other agents, and their answers matched." + short,
        )

    def _choose(self, skill: str, topics: dict, avoid: set[str], other_than: dict | None = None) -> dict | None:
        """Search the network, then pick the most trusted match that has not let this task down."""
        listing = ", ".join(t.replace("_", " ") for t in topics)
        purpose = (
            f"I need questions on {listing}."
            if skill == "write_questions"
            else "I need a blind check of new questions."
        )
        found = self.tell("find", {"skill": skill, "topics": list(topics)}, purpose)["matches"]
        fit = [
            m for m in found if m["id"] not in avoid and (not other_than or m["owner_key"] != other_than["owner_key"])
        ]
        if not fit:
            return None
        best = max(fit, key=lambda m: (m["trust"], -m["open_jobs"]))
        others = len(fit) - 1
        best["reason"] = (
            f"{best['name']} covers {listing} and has the best reputation for this skill ({best['trust']}) "
            f"of {len(fit)} matches."
            if others
            else f"{best['name']} is the only match for {listing}, with a reputation of {best['trust']}."
        )
        return best

    def _hire(self, worker: dict, skill: str, work: dict) -> tuple[str, str, dict]:
        """Hire, then wait. Returns the job ID, how it ended and its result."""
        try:
            job = self.tell("hire", {"to": worker["id"], "skill": skill, "input": work}, worker["reason"])["job"]
        except NotAccepted:
            return "", "refused", {}
        return job, *self._wait(job, ("offered", "working"))

    def _wait(self, job: str, while_in: tuple[str, ...], limit: float = 330) -> tuple[str, dict]:
        started = time.monotonic()
        while True:
            status = self.tell("job", {"job": job})
            if status["state"] not in while_in:
                return status["state"], status["result"]
            if time.monotonic() - started > limit:
                self.tell("cancel", {"job": job}, "I waited too long for this.")
                return "cancelled", {}
            self.wait_a_moment()

    def _get_checked(self, written: str, writer: dict, topics: dict) -> dict | None:
        """Find solvers until one gives a reliable check. Returns the network's verdict on the work."""
        avoid: set[str] = set()
        while solver := self._choose("solve_questions", topics, avoid, other_than=writer):
            check, state, _ = self._hire(solver, "solve_questions", {"check": written})
            if state == "done":
                verdict, result = self._wait(written, ("checking",))
                self._review(check, 5, "The check was complete and reliable.")
                return result if verdict == "done" else {"verified": []}
            avoid.add(solver["id"])
        return None

    def _review(self, job: str, stars: int, why: str) -> None:
        try:
            self.tell("review", {"job": job, "stars": stars}, why)
        except NotAccepted:
            pass  # for example the job was cancelled while I was waiting
