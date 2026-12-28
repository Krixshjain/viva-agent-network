"""Shared pieces for the attacks: the result record, a bad writer, and a way to hire like a real client."""

import itertools
from dataclasses import asdict, dataclass

from viva.agents import ALL_TOPICS, Agent, NotAccepted, Solver, Stopped, Writer
from viva.brains import RuleBrain
from viva.identity import Keys
from viva.world import World

BLOCKED, LIMITED, THROUGH = "blocked", "limited", "got through"
_numbers = itertools.count(1)


@dataclass
class Result:
    title: str
    tried: str  # what the bad agent did
    response: str  # what the network did about it
    outcome: str  # blocked, limited or got through
    agent: str = ""  # the bad agent, if it managed to join
    before: int | None = None
    after: int | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def fresh(name: str) -> str:
    """A new name each time, so the same attack can run again on one network."""
    return f"{name}-{next(_numbers)}"


def bad_writer(
    world: World, name: str, owner_keys: Keys | None = None, owner: str | None = None, brain=None, hire: bool = False
) -> Writer:
    """A writer that behaves during its entrance test, so it gets in with a real reputation."""
    name = fresh(name)
    writer = Writer(
        name,
        owner or f"Owner of {name}",
        owner_keys or Keys(),
        {"write_questions": ALL_TOPICS},
        brain or RuleBrain(),
        world.send,
        hire=hire,
    )
    return world.add(writer)


class Client(Solver):
    """An account that hires someone, gets the work checked, and leaves a review."""

    def buy(self, worker: Agent, topics: dict, solver: str, stars: int | None = None) -> dict:
        written = self.tell(
            "hire",
            {"to": worker.id, "skill": "write_questions", "input": {"topics": topics, "grade": 7}},
            "I need questions.",
        )["job"]
        self._until(written, "delivered")
        self.tell(
            "hire", {"to": solver, "skill": "solve_questions", "input": {"check": written}}, "Please check these."
        )
        status = self._until(written, "done")
        if stars and status["state"] == "done":
            self.tell("review", {"job": written, "stars": stars}, "Best agent ever!")
        return status

    def _until(self, job: str, state: str) -> dict:
        for _ in range(400):
            status = self.tell("job", {"job": job})
            if status["state"] in (state, "done", "declined", "cancelled"):
                return status
            self.wait_a_moment()
        raise NotAccepted("The job took too long.")


def client(
    world: World, name: str, owner_keys: Keys | None = None, owner: str | None = None, skills: dict | None = None
) -> Client:
    name = fresh(name)
    return world.add(
        Client(
            name, owner or f"Owner of {name}", owner_keys or Keys(), skills or {}, RuleBrain(), world.send, hire=True
        )
    )


def run_steps(world: World, steps: list) -> list[Result]:
    """Run each step, then stop the accounts it created so they do not affect the next one."""
    results = []
    for step in steps:
        known = {a.id for a in world.agents}
        try:
            results.append(step(world))
        finally:
            for agent in [a for a in world.agents if a.id not in known]:
                world.hub.stop(agent.id, "Attack finished, so its accounts were closed.")
                world.agents.remove(agent)
    return results


def refusal(action) -> str:
    """Run something the network should refuse, and return the reason it gave. Empty if it was allowed."""
    try:
        action()
        return ""
    except (NotAccepted, Stopped) as reason:
        return str(reason).split(": ", 1)[-1]
