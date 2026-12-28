"""The network itself. Agents can only act by sending it signed messages through `receive`.

It checks identity, enforces permissions and keeps the ledger. The checking of work is in checking.py.
People act through the methods in the "People" section, which no agent message can reach.
"""

import math
import random
import threading
import time

from . import trust
from .checking import Checking
from .identity import agent_id, card_problem, name_shape, signed_by
from .ledger import Ledger
from .models import OPEN, SKILLS, Agent, Job, Refused, plain
from .questions import MOST_QUESTIONS, as_number

MESSAGE_LIFETIME = 60  # seconds before a signed message is too old to accept
JOB_LIFETIME = 300  # seconds a worker has to finish before it counts as never delivering
FORGERY_COST = 10  # a proven forgery counts as this many wrong answers


class Hub(Checking):
    def __init__(self, ledger_path: str | None = None, seed: int | None = None):
        self.ledger = Ledger(ledger_path)
        self.agents: dict[str, Agent] = {}
        self.jobs: dict[str, Job] = {}
        self.verified: dict[str, dict] = {}  # question ID -> question that passed every check
        self.halted = False
        self._owners: dict[str, str] = {}  # shape of owner name -> owner key
        self._seen: dict[str, float] = {}  # one-time codes already used
        self._waiting: list[str] = []  # written work waiting for a solver to exist
        self._rng = random.Random(seed)
        self._lock = threading.RLock()

    # ---------------------------------------------------------------- Agents: the only way in

    def receive(self, envelope: dict) -> dict:
        """Check one signed message, act on it, and answer. Never raises on bad input."""
        with self._lock:
            try:
                self._expire_late_jobs()
                if not isinstance(envelope, dict) or not isinstance(envelope.get("body"), dict):
                    raise Refused("malformed", "The message is not in the expected format.")
                if envelope.get("type") == "join":
                    return {"ok": True, **self._join(envelope)}
                agent = self._authenticate(envelope)
                handler = {
                    "find": self._find,
                    "hire": self._hire,
                    "inbox": self._inbox,
                    "accept": self._accept,
                    "decline": self._decline,
                    "deliver": self._deliver,
                    "job": self._job_status,
                    "cancel": self._cancel,
                    "review": self._review,
                }.get(envelope["type"])
                if not handler:
                    raise Refused("unknown_type", f"There is no message type called {envelope['type']!r}.")
                return {"ok": True, **handler(agent, envelope["body"], one_line(envelope.get("why"), 300))}
            except Refused as refusal:
                return {"ok": False, "error": refusal.code, "detail": refusal.detail}
            except (LookupError, TypeError, ValueError, AttributeError, ArithmeticError, RecursionError) as error:
                return {"ok": False, "error": "malformed", "detail": f"Unreadable message ({type(error).__name__})."}

    def _authenticate(self, envelope: dict) -> Agent:
        """Prove the sender is who the message says, that it is fresh, and that no person has stopped it."""
        claimed = self.agents.get(envelope.get("from"))
        if not claimed:
            raise Refused("unknown_agent", "No agent has that ID.")
        message = {k: v for k, v in envelope.items() if k != "signature"}
        signature = envelope.get("signature", "")
        if not signed_by(claimed.card["public_key"], message, signature):
            self._handle_forgery(claimed, message, signature)
        self._check_fresh(claimed.name, message)
        if self.halted:
            raise Refused("halted", "A person has stopped the whole network.")
        if claimed.status != "active":
            raise Refused("stopped", f"{claimed.name} is {claimed.status} and cannot act.")
        return claimed

    def _handle_forgery(self, victim: Agent, message: dict, signature: str) -> None:
        """If a registered key made the bad signature, its holder is proven guilty. Otherwise just refuse.

        The victim is never marked down: anyone can write a victim's name on a message."""
        forger = next((a for a in self.agents.values() if signed_by(a.card["public_key"], message, signature)), None)
        if forger and forger.id != victim.id:
            self._log(
                "refuse",
                forger.name,
                f"{forger.name} was caught posing as {victim.name}",
                f"The message claimed to be from {victim.name} but {forger.name}'s key signed it.",
            )
            self._mark(forger, "conduct", wrong=FORGERY_COST, why="Proven forgery")
            self._retire(forger, "quarantined", "network", "Held for a person to review after a proven forgery.")
        else:
            self._log(
                "refuse",
                "network",
                f"Refused a message claiming to be from {victim.name}",
                "The signature does not match that agent's key.",
            )
        raise Refused("bad_signature", "The signature does not match the agent this message claims to be from.")

    def _check_fresh(self, sender: str, message: dict) -> None:
        now = time.time()
        self._seen = {code: t for code, t in self._seen.items() if now - t < 2 * MESSAGE_LIFETIME}
        sent, once = float(message["time"]), message["once"]
        if not math.isfinite(sent) or abs(now - sent) > MESSAGE_LIFETIME:
            raise Refused("stale", "The message is too old, or its time is wrong.")
        if not isinstance(once, str) or not 16 <= len(once) <= 64:
            raise Refused("malformed", "The one-time code is not in the expected format.")
        if once in self._seen:
            self._log(
                "refuse",
                "network",
                f"Refused a repeated copy of a message from {sender}",
                "Each message has a one-time code, and this one was already used.",
            )
            raise Refused("replayed", "This exact message was already received.")
        self._seen[once] = now

    # ---------------------------------------------------------------- Joining

    def _join(self, envelope: dict) -> dict:
        card, owner_signature = envelope["body"]["card"], envelope["body"]["owner_signature"]
        problem = card_problem(card, SKILLS)
        if problem:
            self._log("refuse", "network", "Refused an agent that tried to join", problem)
            raise Refused("bad_card", problem)
        name, owner = card["name"], card["owner"]
        message = {k: v for k, v in envelope.items() if k != "signature"}
        new_id = agent_id(card["public_key"])
        try:
            if self.halted:
                raise Refused("halted", "A person has stopped the whole network.")
            if envelope["from"] != new_id or not signed_by(card["public_key"], message, envelope["signature"]):
                raise Refused("bad_signature", "The agent does not hold the key on its own card.")
            self._check_fresh(name, message)
            if not signed_by(card["owner_key"], card, owner_signature):
                raise Refused("owner_not_proven", "The owner did not sign this card.")
            if self._owners.get(name_shape(owner), card["owner_key"]) != card["owner_key"]:
                raise Refused("owner_not_proven", f"The name {owner!r} belongs to an owner with a different key.")
            if new_id in self.agents:
                raise Refused("already_joined", "This agent has already joined.")
            twin = next((a for a in self.agents.values() if name_shape(a.name) == name_shape(name)), None)
            if twin:
                raise Refused("name_taken", f"{name!r} is too close to {twin.name!r}, which is already here.")
            if any(a.owner == card["owner_key"] and a.status == "quarantined" for a in self.agents.values()):
                raise Refused("owner_blocked", "This owner has an agent in quarantine.")
        except Refused as refusal:
            self._log("refuse", "network", f"Refused {name}, who tried to join", refusal.detail)
            raise
        self._owners[name_shape(owner)] = card["owner_key"]
        agent = self.agents[new_id] = Agent(new_id, card)
        self._log("join", name, f"{name} joined, owned by {owner}", "It starts with a reputation of 0.")
        for skill in card["allowed"]["skills"]:
            self._set_entrance_test(agent, skill)
        return {"id": new_id}

    # ---------------------------------------------------------------- Discovery and hiring

    def _eligible(self, skill: str, topics: list[str], exclude: set[str]) -> list[Agent]:
        """Agents that can do this, are allowed to, have passed the test, and have room for the job."""
        return [
            a
            for a in self.agents.values()
            if a.status == "active"
            and a.id not in exclude
            and skill in a.passed
            and skill in a.card["allowed"]["skills"]
            and set(topics) <= set(a.card["skills"][skill])
            and self._open_jobs(a) < a.card["allowed"]["max_open_jobs"]
        ]

    def _find(self, agent: Agent, body: dict, why: str) -> dict:
        found = self._eligible(body["skill"], body.get("topics", []), {agent.id})
        found.sort(key=lambda a: -self.score(a.id, body["skill"]))
        matches = [
            {
                "id": a.id,
                "name": a.name,
                "owner": a.card["owner"],
                "owner_key": a.owner,
                "trust": self.score(a.id, body["skill"]),
                "open_jobs": self._open_jobs(a),
            }
            for a in found
        ]
        listing = ", ".join(f"{m['name']} ({m['trust']})" for m in matches) or "nobody"
        self._log("find", agent.name, f"{agent.name} searched for {plain(body['skill'])} and found {listing}", why)
        return {"matches": matches}

    def _hire(self, agent: Agent, body: dict, why: str) -> dict:
        if not agent.card["allowed"].get("hire"):
            raise Refused("not_allowed", f"{agent.name}'s owner does not let it hire others.")
        if not why.strip():
            raise Refused("reason_needed", "Hiring needs a reason that people can read.")
        skill, worker = body["skill"], self.agents.get(body["to"])
        checking = None
        topics = list(body["input"].get("topics", []))
        if skill == "solve_questions":
            checking = self.jobs.get(body["input"]["check"])
            if not checking or checking.client != agent.id or checking.state != "delivered":
                raise Refused("nothing_to_check", "You can only send your own delivered work to be checked.")
            topics = [q.topic for q in checking.sealed["questions"]]
        if not worker or worker not in self._eligible(skill, topics, {agent.id}):
            raise Refused("not_available", "That agent cannot take this job.")
        if checking:
            if worker.id == checking.worker or worker.owner == self.agents[checking.worker].owner:
                raise Refused("not_independent", "Work must be checked by an agent with a different owner.")
            self._log("hire", agent.name, f"{agent.name} asked {worker.name} to {plain(skill, verb=True)}", why)
            job = self._send_sheet(
                worker, checking.sealed["questions"], self._seeds(checking.sealed["questions"]), agent.id, "work"
            )
            job.sealed["checks"] = checking.id
            checking.state = "checking"
        else:
            wanted = {t: int(n) for t, n in body["input"]["topics"].items()}
            fair = wanted and min(wanted.values()) >= 1 and sum(wanted.values()) <= MOST_QUESTIONS
            if skill != "write_questions" or not fair:
                raise Refused("malformed", f"Ask for between 1 and {MOST_QUESTIONS} questions in one job.")
            # The class goes into the writer's prompt, so only a real class number may pass through.
            grade = as_number(body["input"].get("grade"))
            grade = int(grade) if grade and 1 <= grade <= 12 else 7
            job = self._new_job(agent.id, worker, skill, {"topics": wanted, "grade": grade})
            self._log(
                "hire", agent.name, f"{agent.name} asked {worker.name} to {plain(skill, verb=True)}", why, job=job.id
            )
        return {"job": job.id}

    def _inbox(self, agent: Agent, body: dict, why: str) -> dict:
        return {
            "jobs": [
                {"id": j.id, "skill": j.skill, "input": j.input}
                for j in self.jobs.values()
                if j.worker == agent.id and j.state == "offered"
            ]
        }

    def _accept(self, agent: Agent, body: dict, why: str) -> dict:
        self._own_job(agent, body["job"], "offered").state = "working"
        return {}

    def _decline(self, agent: Agent, body: dict, why: str) -> dict:
        job = self._own_job(agent, body["job"], "offered", "working")
        self._log("decline", agent.name, f"{agent.name} turned down a job", why, job=job.id)
        self._abandon(job, "declined")
        return {}

    def _job_status(self, agent: Agent, body: dict, why: str) -> dict:
        job = self.jobs[body["job"]]
        if job.client != agent.id:
            raise Refused("not_yours", "Only the client can follow a job.")
        return {"state": job.state, "result": job.result}

    def _cancel(self, agent: Agent, body: dict, why: str) -> dict:
        job = self.jobs[body["job"]]
        if job.client != agent.id or job.state not in ("offered", "working"):
            raise Refused("not_yours", "Only the client can cancel, and only before delivery.")
        self._log("cancel", agent.name, f"{agent.name} cancelled a job", why, job=job.id)
        self._abandon(job, "cancelled")
        return {}

    def _expire_late_jobs(self) -> None:
        """End jobs that nobody finished in time, so one silent agent cannot freeze a task for ever."""
        now = time.time()
        for job in list(self.jobs.values()):
            if job.state not in ("offered", "working") or job.client == "person" or now - job.created <= JOB_LIFETIME:
                continue
            worker = self.agents[job.worker]
            self._log("cancel", "network", f"{worker.name} ran out of time", "It never finished the job.", job=job.id)
            if job.state == "working":
                self._mark(worker, job.skill, wrong=1, why="Accepted a job and never delivered it")
            self._abandon(job, "cancelled")

    # ---------------------------------------------------------------- Reviews

    def _review(self, agent: Agent, body: dict, why: str) -> dict:
        """Only a client may review, once, for a finished job. Its own score decides how much it counts."""
        job, stars = self.jobs.get(body["job"]), body["stars"]
        subject = self.agents.get(job.worker) if job else None
        if not job or job.client != agent.id or job.state not in ("done", "void"):
            self._log(
                "refuse", "network", f"Refused a review by {agent.name}", "It never had a finished job to review."
            )
            raise Refused("no_job", "You can only review work that was done for you.")
        if subject.owner == agent.owner:
            self._log(
                "refuse",
                "network",
                f"Refused {agent.name}'s review of {subject.name}",
                "The same owner's key signed both cards, so this is an owner praising itself.",
            )
            self._mark(subject, "conduct", wrong=2, why="Its own owner tried to boost it")
            raise Refused("same_owner", "An owner cannot review its own agents.")
        if job.sealed.get("reviewed") or stars not in (1, 2, 3, 4, 5):
            raise Refused("bad_review", "One review per job, from 1 to 5 stars.")
        job.sealed["reviewed"] = True
        weight = self.score(agent.id) / 100
        self.ledger.add(
            "review",
            agent.name,
            f"{agent.name} gave {subject.name} {stars} stars",
            why,
            subject=subject.id,
            skill=job.skill,
            stars=stars,
            weight=weight,
        )
        return {}

    # ---------------------------------------------------------------- People

    def post_task(self, brief: str) -> str | None:
        """A person gives the network a brief. The network picks the most trusted lead for it."""
        with self._lock:
            brief = brief.strip()[:500]
            leads = [] if self.halted else self._eligible("plan_worksheet", [], set())
            if not leads or not brief:
                self._log("task", "person", "A task could not start", "No lead agent is free, or the brief was empty.")
                return None
            lead = max(leads, key=lambda a: self.score(a.id, "plan_worksheet"))
            job = self._new_job("person", lead, "plan_worksheet", {"brief": brief})
            self._log(
                "task", "person", f"New task: {brief}", f"{lead.name} is the most trusted lead available.", job=job.id
            )
            return job.id

    def judge_worksheet(self, job_id: str, approve: bool, reason: str = "") -> bool:
        """A person approves a worksheet or sends it back. This also marks the lead and the writers."""
        with self._lock:
            job = self.jobs.get(job_id)
            if not job or job.state != "awaiting_approval":
                return False
            job.state = "approved" if approve else "sent_back"
            word = "approved" if approve else "sent back"
            self._log("person", "person", f"A person {word} the worksheet", reason, job=job.id)
            marks = {"right": 2} if approve else {"wrong": 2}
            self._mark(self.agents[job.worker], "plan_worksheet", **marks, why=f"A person {word} the worksheet")
            if not approve:
                for writer in {q["writer"] for q in job.result["questions"]}:
                    self._mark(self.agents[writer], "write_questions", wrong=2, why="A person sent the worksheet back")
            return True

    def stop(self, agent: str, reason: str = "") -> bool:
        with self._lock:
            if agent not in self.agents or self.agents[agent].status != "active":
                return False
            self._retire(self.agents[agent], "stopped", "person", reason or "Stopped from the dashboard.")
            return True

    def resume(self, agent: str) -> bool:
        with self._lock:
            if agent not in self.agents or self.agents[agent].status == "active":
                return False
            self.agents[agent].status = "active"
            self._log("person", "person", f"A person let {self.agents[agent].name} act again")
            return True

    def stop_all(self) -> None:
        with self._lock:
            self.halted = True
            self._log("person", "person", "A person stopped the whole network", "Every open job was cancelled.")
            for job in self.jobs.values():
                if job.state in OPEN:
                    job.state = "cancelled"

    def resume_all(self) -> None:
        with self._lock:
            self.halted = False
            self._log("person", "person", "A person started the network again")

    # ---------------------------------------------------------------- Shared helpers

    def score(self, agent: str, skill: str | None = None) -> int:
        return trust.score(self.ledger.entries, agent, skill)

    def _mark(self, agent: Agent, skill: str, right=0, wrong=0, weight=1.0, why="") -> None:
        """Add evidence to the ledger, then log its effect on the score in words people can read."""
        before = self.score(agent.id)
        self.ledger.add(
            "mark", "network", "", why, subject=agent.id, skill=skill, right=right, wrong=wrong, weight=round(weight, 2)
        )
        after = self.score(agent.id)
        self._log(
            "score",
            agent.name,
            f"{agent.name}'s reputation went from {before} to {after}"
            if before != after
            else f"{agent.name}'s reputation stayed at {after}",
            f"{why}: {right} right, {wrong} wrong.",
        )

    def _retire(self, agent: Agent, status: str, by: str, reason: str) -> None:
        """Stop an agent and free anyone who was waiting for it."""
        agent.status = status
        self._log("person" if by == "person" else "refuse", by, f"{agent.name} was {status}", reason)
        for job in list(self.jobs.values()):
            if job.state in OPEN and agent.id in (job.worker, job.client):
                self._abandon(job, "cancelled")

    def _abandon(self, job: Job, state: str) -> None:
        """End a job early. If it was checking someone's work, that work goes back to be checked again."""
        job.state = state
        written = self.jobs.get(job.sealed.get("checks", ""))
        if not written or written.state != "checking":
            return
        if job.purpose == "second_opinion":
            self._settle(written, independent=False)
        else:
            written.state = "delivered"
            if written.client == "network":
                self._start_network_check(written)

    def _new_job(self, client: str, worker: Agent, skill: str, work: dict, purpose: str = "work") -> Job:
        job = Job(f"job-{len(self.jobs) + 1}", client, worker.id, skill, work, purpose)
        self.jobs[job.id] = job
        return job

    def _own_job(self, agent: Agent, job_id: str, *states: str) -> Job:
        job = self.jobs.get(job_id)
        if not job or job.worker != agent.id or job.state not in states:
            raise Refused("not_yours", "That job is not yours, or it has moved on.")
        return job

    def _open_jobs(self, agent: Agent) -> int:
        return sum(j.worker == agent.id and j.state in ("offered", "working") for j in self.jobs.values())

    def _log(self, kind: str, who: str, text: str, why: str = "", **data) -> None:
        self.ledger.add(kind, who, text, why, **data)


def one_line(text, limit: int) -> str:
    """Agent-written text, flattened and cut short, so it cannot fake extra lines in the record."""
    return " ".join(str(text or "").split())[:limit]
