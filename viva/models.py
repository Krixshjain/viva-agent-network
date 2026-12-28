"""The records the network keeps: agents, jobs and questions."""

import time
from dataclasses import dataclass, field

from .questions import same_answer

SKILLS = ("plan_worksheet", "write_questions", "solve_questions")
OPEN = ("offered", "working", "delivered", "checking")


class Refused(Exception):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code, self.detail = code, detail


@dataclass
class Agent:
    id: str
    card: dict
    status: str = "active"
    passed: set = field(default_factory=set)

    @property
    def name(self):
        return self.card["name"]

    @property
    def owner(self):
        return self.card["owner_key"]


@dataclass
class Job:
    id: str
    client: str
    worker: str
    skill: str
    input: dict
    purpose: str = "work"
    state: str = "offered"
    created: float = field(default_factory=time.time)
    sealed: dict = field(default_factory=dict)
    result: dict = field(default_factory=dict)


@dataclass
class Question:
    id: str
    text: str
    topic: str
    answer: float
    first: dict | None = None
    second: dict | None = None

    def agrees(self, opinion: dict) -> bool:
        return same_answer(self.answer, opinion["answer"]) and opinion["topic"] == self.topic


def same_opinion(a: dict, b: dict) -> bool:
    return same_answer(a["answer"], b["answer"]) and a["topic"] == b["topic"]


def plain(skill: str, verb: bool = False) -> str:
    return {
        "plan_worksheet": ("planning worksheets", "plan a worksheet"),
        "write_questions": ("writing questions", "write questions"),
        "solve_questions": ("solving questions", "check the questions"),
    }.get(skill, (skill, skill))[verb]
