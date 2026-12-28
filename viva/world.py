"""Sets up the network with its honest agents and gives each one a turn.

Three agents do the task: Tara leads, Quill writes, Sol solves. Two reserves, Inka and Abacus, give
Tara a real choice, supply second opinions, and take over if someone fails. Each has a different owner.
"""

import time

from .agents import ALL_TOPICS, Agent, Lead, Solver, Writer
from .brains import choose_brains
from .hub import Hub
from .identity import Keys


class World:
    def __init__(self, hub: Hub, offline: bool = True, send=None, pause: float = 0):
        self.hub, self.pause = hub, pause
        self.brain, self.solver_brain = choose_brains(offline)
        self._send = send or hub.receive
        self.agents: list[Agent] = []

    def send(self, envelope: dict) -> dict:
        """Pass a message to the network. The pause lets people follow along and press stop."""
        if self.pause and envelope.get("type") in ("hire", "deliver", "find", "review", "join"):
            time.sleep(self.pause)
        return self._send(envelope)

    def add(self, agent: Agent) -> Agent:
        """Join an agent and let everyone work until the entrance tests are done."""
        self.agents.append(agent)
        agent.wait_a_moment = self.give_turns
        agent.join()
        self.settle()
        return agent

    def give_turns(self) -> None:
        for agent in list(self.agents):
            agent.take_turn()

    def settle(self) -> None:
        while any([agent.take_turn() for agent in list(self.agents)]):
            pass

    def add_honest_agents(self) -> None:
        every = ALL_TOPICS
        self.sol = self.add(Solver("Sol", "Numera", Keys(), {"solve_questions": every}, self.solver_brain, self.send))
        self.abacus = self.add(
            Solver("Abacus", "Countable", Keys(), {"solve_questions": every}, self.solver_brain, self.send)
        )
        self.quill = self.add(
            Writer("Quill", "Inkwell Labs", Keys(), {"write_questions": every}, self.brain, self.send)
        )
        # Inka can also solve, but its owner only allows it to write.
        self.inka = self.add(
            Writer(
                "Inka",
                "Paperplane",
                Keys(),
                {"write_questions": ["percentages", "ratio", "averages", "simple_interest"], "solve_questions": every},
                self.brain,
                self.send,
                only=["write_questions"],
            )
        )
        self.tara = self.add(
            Lead("Tara", "Sunrise School", Keys(), {"plan_worksheet": every}, self.brain, self.send, hire=True)
        )

    def run_task(self, brief: str) -> str | None:
        job = self.hub.post_task(brief)
        self.settle()
        return job
