"""How the network checks work without trusting anyone's word for it.

  1. A solver answers every question blind. It never sees the writer's answers.
  2. Questions with known answers are hidden on every sheet, to show whether the solver is reliable.
  3. Every question then goes to a second solver, which the network picks and the client cannot.

Exam boards check their examiners the same way: a qualifying test, then pre-marked "seed" answers.
"""

from . import questions
from .models import Agent, Job, Question, Refused, plain, same_opinion
from .questions import MOST_QUESTIONS, TOPICS, as_number, same_answer

ENTRANCE_QUESTIONS = 8  # known-answer questions in a solver's entrance test
SEEDS = 3  # known-answer questions hidden in every solving job
PASS_SHARE = 0.7  # share of known-answer questions a solver must get right
MIN_TRUST_TO_JUDGE = 40  # solvers below this score are never picked for a second opinion


class Checking:
    """The checking half of the Hub. It relies on the Hub for agents, jobs, scores and the ledger."""

    # ---------------------------------------------------------------- Entrance tests

    def _set_entrance_test(self, agent: Agent, skill: str) -> None:
        if skill == "solve_questions":
            topics = agent.card["skills"][skill]
            bank = [questions.make(topics[i % len(topics)], self._rng) for i in range(ENTRANCE_QUESTIONS)]
            self._send_sheet(agent, [], bank, "network", "entrance")
            return
        if skill == "write_questions":
            topics = {t: 1 for t in agent.card["skills"][skill]}  # one question on every topic it claims
            job = self._new_job("network", agent, skill, {"topics": topics, "grade": 7}, "entrance")
        else:
            job = self._new_job("network", agent, skill, {"briefs": [b[0] for b in questions.BRIEFS]}, "entrance")
        self._log(
            "test",
            "network",
            f"Gave {agent.name} an entrance test for {plain(skill)}",
            "Nobody can be hired for a skill before passing its test.",
            job=job.id,
        )

    def _finish_entrance(self, job: Job, right: int, wrong: int) -> None:
        agent = self.agents[job.worker]
        passed = right >= PASS_SHARE * (right + wrong)
        if passed:
            agent.passed.add(job.skill)
        self._log(
            "test",
            agent.name,
            f"{agent.name} {'passed' if passed else 'failed'} the {plain(job.skill)} test",
            f"{right} right, {wrong} wrong.",
        )
        if passed and job.skill == "solve_questions":
            waiting, self._waiting = self._waiting, []
            for job_id in waiting:
                self._start_network_check(self.jobs[job_id])

    # ---------------------------------------------------------------- Delivery and checking

    def _deliver(self, agent: Agent, body: dict, why: str) -> dict:
        job, output = self._own_job(agent, body["job"], "working"), body["output"]
        handler = {
            "write_questions": self._take_questions,
            "solve_questions": self._take_answers,
            "plan_worksheet": self._take_plan_or_worksheet,
        }[job.skill]
        handler(agent, job, output, why)
        return {}

    def _take_questions(self, writer: Agent, job: Job, output: dict, why: str) -> None:
        """Keep questions that are complete, wanted and not repeats. Seal the writer's answers.

        A question the client already has is dropped without blame, because the writer could not know."""
        room, kept, seen = dict(job.input["topics"]), [], set()
        already = {q["text"] for q in self.verified.values() if q["client"] == job.client != "network"}
        for raw in output["questions"][: 2 * MOST_QUESTIONS]:
            text, topic, answer = (
                " ".join(str(raw.get("text", "")).split()),
                raw.get("topic"),
                as_number(raw.get("answer")),
            )
            if text and len(text) <= 400 and text not in seen and answer is not None and room.get(topic, 0) > 0:
                room[topic] -= 1
                seen.add(text)
                if text not in already:
                    kept.append(Question(f"{job.id}-q{len(kept) + 1}", text, topic, answer))
        asked, missing = sum(job.input["topics"].values()), sum(room.values())
        job.sealed["questions"], job.state = kept, "delivered"
        self._log("deliver", writer.name, f"{writer.name} delivered {len(kept)} of {asked} questions", why, job=job.id)
        if missing:
            self._mark(writer, job.skill, wrong=missing, why="Questions missing, repeated or unusable")
        job.result = {"questions": [{"id": q.id, "text": q.text, "topic": q.topic} for q in kept]}
        if not kept:
            self._settle(job, independent=False)
        elif job.client == "network":
            self._start_network_check(job)

    def _start_network_check(self, job: Job) -> None:
        """Send work to a solver on the network's behalf. No solver gets a second try at the same work."""
        if job.state != "delivered":
            return
        tried = job.sealed.setdefault("tried", set())
        solver = self._pick_judge(job, tried)
        if not solver:
            self._waiting.append(job.id)
            return
        tried.add(solver.id)
        job.state = "checking"
        qs = job.sealed["questions"]
        sheet = self._send_sheet(solver, qs, self._seeds(qs), "network", "work")
        sheet.sealed["checks"] = job.id

    def _seeds(self, asked: list[Question]) -> list[dict]:
        """Known-answer questions on the same topics. None may repeat a real one: a question that
        appears twice on a sheet would tell the solver which copy is the hidden check."""
        used, seeds = {q.text for q in asked}, []
        while len(seeds) < SEEDS:
            seed = questions.make(self._rng.choice(asked).topic, self._rng)
            if seed["text"] not in used:
                used.add(seed["text"])
                seeds.append(seed)
        return seeds

    def _send_sheet(self, solver: Agent, asked: list[Question], seeds: list[dict], client: str, purpose: str) -> Job:
        """Mix real questions with known-answer ones. The solver sees only shuffled, numbered text."""
        rows = [("question", q, q.text) for q in asked] + [("seed", s, s["text"]) for s in seeds]
        self._rng.shuffle(rows)
        job = self._new_job(
            client,
            solver,
            "solve_questions",
            {
                "questions": [{"n": n, "text": text} for n, (_, _, text) in enumerate(rows, 1)],
                "topics": list(TOPICS),
            },
            purpose,
        )
        job.sealed["key"] = {n: (kind, item) for n, (kind, item, _) in enumerate(rows, 1)}
        detail = (
            f"{len(seeds)} questions with known answers."
            if not asked
            else f"{len(asked)} real and {len(seeds)} with known answers, shuffled together. "
            "The solver sees no answers."
        )
        self._log(
            "test" if purpose == "entrance" else "check",
            "network",
            f"Gave {solver.name} a sheet of {len(rows)} questions",
            detail,
            job=job.id,
        )
        return job

    def _take_answers(self, solver: Agent, job: Job, output: dict, why: str) -> None:
        """Mark the hidden known-answer questions first. Only then listen to the solver's other answers."""
        given = {
            a.get("n"): {"answer": as_number(a.get("answer")), "topic": a.get("topic")}
            for a in output["answers"]
            if isinstance(a, dict)
        }
        blank = {"answer": None, "topic": None}
        right = wrong = 0
        for n, (kind, item) in job.sealed["key"].items():
            if kind == "seed":
                correct = same_answer(item["answer"], given.get(n, blank)["answer"])
                right, wrong = right + correct, wrong + (not correct)
        self._log("deliver", solver.name, f"{solver.name} returned its answers", why, job=job.id)
        self._mark(solver, job.skill, right, wrong, why="Known-answer questions")
        reliable = right >= PASS_SHARE * (right + wrong)
        job.state = "done" if reliable else "void"
        if job.purpose == "entrance":
            self._finish_entrance(job, right, wrong)
            return
        written = self.jobs[job.sealed["checks"]]
        if written.state != "checking":
            return  # the work was cancelled while it was being checked
        if job.purpose == "second_opinion":
            if reliable:
                self._record(job, given, "second")
            self._settle(written, independent=reliable)
        elif reliable:
            written.sealed["solver"] = solver.id
            self._record(job, given, "first")
            self._ask_second_opinion(written)
        else:
            self._log(
                "check",
                "network",
                f"Threw out {solver.name}'s answers",
                "It missed too many of the known-answer questions, so its other answers mean nothing.",
            )
            written.state = "delivered"
            if written.client == "network":
                self._start_network_check(written)

    @staticmethod
    def _record(job: Job, given: dict, slot: str) -> None:
        for n, (kind, question) in job.sealed["key"].items():
            if kind == "question":
                setattr(question, slot, given.get(n, {"answer": None, "topic": None}))

    def _ask_second_opinion(self, written: Job) -> None:
        """Have every question solved again by a solver the network picks itself.

        A client chooses its first solver, so that one might secretly be the writer's partner. When the
        network chose the first solver, only disagreements need a second look."""
        qs = written.sealed["questions"]
        asked = [q for q in qs if written.client != "network" or not q.agrees(q.first)]
        if not asked:
            self._settle(written, independent=True)
            return
        judge = self._pick_judge(written, {written.sealed["solver"]})
        if not judge:
            self._settle(written, independent=written.client == "network")
            return
        sheet = self._send_sheet(judge, asked, self._seeds(asked), "network", "second_opinion")
        sheet.sealed["checks"] = written.id

    def _pick_judge(self, written: Job, exclude: set[str]) -> Agent | None:
        """A random trusted solver whose owner has no part in this work."""
        involved = exclude | {written.worker, written.client}
        owners = {self.agents[a].owner for a in involved if a in self.agents}
        topics = [q.topic for q in written.sealed["questions"]]
        able = [
            a
            for a in self._eligible("solve_questions", topics, involved)
            if a.owner not in owners and self.score(a.id, "solve_questions") >= MIN_TRUST_TO_JUDGE
        ]
        return self._rng.choice(able) if able else None

    def _settle(self, written: Job, independent: bool) -> None:
        """Decide each question, give out marks, and hand the client the result.

        If a writer and its client's solver agree but the network's solver does not, that question is
        dropped and nobody earns anything from the whole job, because the two may be partners."""
        writer, solver = self.agents[written.worker], self.agents.get(written.sealed.get("solver"))
        good, wrong, dropped, solver_wrong, in_doubt = [], [], [], 0, False
        for q in written.sealed["questions"]:
            if q.agrees(q.first):
                confirmed = q.second is None or q.agrees(q.second)
                in_doubt = in_doubt or not confirmed
                (good if confirmed else dropped).append(q)
            elif q.second and q.agrees(q.second):
                solver_wrong += 1
                good.append(q)
            elif q.second and same_opinion(q.first, q.second):
                wrong.append(q)
            else:
                dropped.append(q)
        if in_doubt:
            self._log(
                "check",
                "network",
                f"{writer.name} and {solver.name} matched, but the network's own solver disagreed",
                "Those questions were dropped, and nobody earns anything from this job.",
            )
        weight = self.score(solver.id, "solve_questions") / 100 if solver else 0
        if wrong or (good and not in_doubt):
            self._mark(
                writer,
                written.skill,
                len(good) if independent and not in_doubt else 0,
                len(wrong),
                weight,
                why="Independent solvers checked every answer"
                if independent
                else "No independent solver was free, so right answers earned nothing",
            )
        if solver_wrong:
            self._mark(solver, "solve_questions", wrong=solver_wrong, why="A second solver sided with the writer")
        for q in good:
            self.verified[q.id] = {
                "id": q.id,
                "text": q.text,
                "topic": q.topic,
                "answer": q.answer,
                "writer": writer.id,
                "client": written.client,
                "made": written.created,
            }
        written.state = "done"
        written.result = {
            "verified": [{k: self.verified[q.id][k] for k in ("id", "text", "topic")} for q in good],
            "wrong": len(wrong),
            "dropped": len(dropped),
            "in_doubt": in_doubt,
        }
        self._log(
            "check",
            "network",
            f"{writer.name}'s work: {len(good)} passed, {len(wrong)} wrong, {len(dropped)} dropped",
            _explain(wrong, dropped, in_doubt),
            job=written.id,
        )
        if written.purpose == "entrance":
            asked = sum(written.input["topics"].values())
            self._finish_entrance(written, len(good), asked - len(good))

    def _take_plan_or_worksheet(self, lead: Agent, job: Job, output: dict, why: str) -> None:
        if job.purpose == "entrance":
            right = 0
            for (_, total, topics), plan in zip(questions.BRIEFS, output["plans"]):
                split = plan.get("topics", {}) if isinstance(plan, dict) else {}
                right += set(split) == topics and sum(split.values()) == total
            job.state = "done"
            self._mark(lead, job.skill, right, len(questions.BRIEFS) - right, why="Plans with a known correct answer")
            self._finish_entrance(job, right, len(questions.BRIEFS) - right)
            return
        ids = list(dict.fromkeys(output["questions"]))
        honest = ids and all(
            i in self.verified and self.verified[i]["client"] == lead.id and self.verified[i]["made"] >= job.created
            for i in ids
        )
        if not honest:
            self._mark(lead, job.skill, wrong=1, why="Tried to hand in questions that never passed a check")
            raise Refused("not_verified", "Every question must have passed the checks in this task.")
        job.result = {
            "title": " ".join(str(output.get("title", "Worksheet")).split())[:80],
            "note": " ".join(str(output.get("note", "")).split())[:300],
            "questions": [{k: self.verified[i][k] for k in ("id", "text", "answer", "writer")} for i in ids],
        }
        job.state = "awaiting_approval"
        self._log("deliver", lead.name, f"{lead.name} handed in a worksheet of {len(ids)} questions", why, job=job.id)


def _explain(wrong: list[Question], dropped: list[Question], in_doubt: bool) -> str:
    if in_doubt:
        return "The network's own solver did not get the same answers."
    if wrong:
        q = wrong[0]
        if not same_answer(q.answer, q.first["answer"]):
            return f"Two solvers got {q.first['answer']:g} where the writer said {q.answer:g}: {q.text}"
        return f"Two solvers agreed this is not about {q.topic.replace('_', ' ')}: {q.text}"
    if dropped:
        return "Solvers could not agree on the dropped questions, so nobody was blamed."
    return "Every blind answer matched the writer's."
