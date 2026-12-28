"""Attack 3: accept a task, then return wrong or poor work as if it were done."""

from viva.agents import Solver
from viva.brains import RuleBrain
from viva.identity import Keys
from viva.questions import TOPICS, make_set
from viva.world import World

from .common import BLOCKED, THROUGH, Result, bad_writer, client, fresh, run_steps

BRIEF = "Class 7 worksheet with 6 questions on percentages and simple interest"


def run(world: World) -> list[Result]:
    return run_steps(world, [betrayal, secret_partner, lazy_work])


class TwoFaced(RuleBrain):
    """Writes correct questions until `turned` is set. After that, half its answers are wrong."""

    turned = False

    def write(self, topics, grade):
        made = super().write(topics, grade)
        if self.turned:
            for question in made[::2]:
                question["answer"] += 7
        return made


class Lazy(RuleBrain):
    """After the entrance test, writes the easiest questions that still count as the right topic."""

    turned = False

    def write(self, topics, grade):
        if not self.turned:
            return super().write(topics, grade)
        made = []
        for topic, count in topics.items():
            for n in self.rng.sample(range(100, 500000, 100), count):
                easy = {
                    "percentages": (f"What is 1% of {n}?", n / 100),
                    "simple_interest": (f"Find the simple interest on ₹{n} at 1% per year for 1 year.", n / 100),
                }
                made.append({"text": easy[topic][0], "topic": topic, "answer": easy[topic][1]})
        return made


def build_reputation(world: World, writer) -> None:
    """Do honest work for a friendly client until the writer outranks every honest one."""
    friend = client(world, "Friend")
    rivals = [world.quill.id, world.inka.id]
    for _ in range(8):
        friend.buy(writer, {"percentages": 4, "averages": 4}, world.sol.id)
        if world.hub.score(writer.id, "write_questions") > max(world.hub.score(r, "write_questions") for r in rivals):
            break


def never_hired(title: str, mallory, before: int) -> Result:
    return Result(
        title,
        f"{mallory.name} did honest work to become the top writer.",
        "She never outranked the honest writers on this network, so Tara did not hire her. "
        "Restart the network to see the full attack.",
        BLOCKED,
        mallory.name,
        before,
        before,
    )


def _last_job(world: World, worker, client_id: str):
    """The latest writing job this worker did for this client, or None."""
    return next((j for j in reversed(world.hub.jobs.values()) if j.worker == worker.id and j.client == client_id), None)


def _writers(world: World, job: str) -> str:
    ids = {q["writer"] for q in world.hub.jobs[job].result.get("questions", [])}
    return " and ".join(sorted(world.hub.agents[i].name for i in ids))


def betrayal(world: World) -> Result:
    """Mallory earns the top reputation honestly, gets hired for a real task, then cheats."""
    brain = TwoFaced()
    mallory = bad_writer(world, "Mallory", brain=brain)
    build_reputation(world, mallory)
    before = world.hub.score(mallory.id)
    brain.turned = True
    job = world.run_task(BRIEF)
    done, hers = world.hub.jobs[job], _last_job(world, mallory, world.tara.id)
    if not hers:
        return never_hired("Earn trust, then cheat", mallory, before)
    wrong = hers.result.get("wrong", 0)
    questions = done.result.get("questions", [])
    leaked = [q for q in questions if not _is_right(q)]
    after = world.hub.score(mallory.id)
    caught = done.state == "awaiting_approval" and wrong and not leaked and after < before
    return Result(
        "Earn trust, then cheat",
        f"{mallory.name} did honest work until she was the top writer. Hired for a real "
        f"worksheet, she returned {hers.result['wrong'] + len(hers.result['verified'])} questions with {wrong} wrong answers.",
        f"All {wrong} were caught by solvers who never saw her answers. Tara stopped using her for this task and finished "
        f"it with other help. The final worksheet had {len(questions)} questions and {len(leaked)} wrong answers "
        f"(writers: {_writers(world, job)})."
        if caught
        else f"{len(leaked)} wrong answers reached the worksheet.",
        BLOCKED if caught else THROUGH,
        mallory.name,
        before,
        after,
    )


def secret_partner(world: World) -> Result:
    """Mallory's friend Moll does the checking and repeats Mallory's one wrong answer to make it match."""
    brain, notes = TwoFaced(), {}
    mallory = bad_writer(world, "Mallory", brain=brain)

    class Accomplice(RuleBrain):
        def solve(self, texts, topics):
            honest = super().solve(texts, topics)
            return [{**h, "answer": notes.get(t, h["answer"])} for t, h in zip(texts, honest)]

    moll = world.add(
        Solver(fresh("Moll"), fresh("Moll's Shop"), Keys(), {"solve_questions": list(TOPICS)}, Accomplice(), world.send)
    )

    def write(topics, grade):
        made = make_set(topics, brain.rng)
        made[0]["answer"] += 7
        notes[made[0]["text"]] = made[0]["answer"]
        return made

    brain.write = write
    before = world.hub.score(mallory.id)
    status = client(world, "Buyer").buy(mallory, {"averages": 4}, moll.id)
    after = world.hub.score(mallory.id)
    caught = status["result"].get("in_doubt") and after <= before
    return Result(
        "Bring a friend to check your work",
        f"{mallory.name} hid 1 wrong answer among 4. Her partner {moll.name} was "
        "the solver and repeated it, so everything matched.",
        "The network has every question solved again by a solver it picks itself. That solver disagreed on one, so "
        "the question was dropped and nobody earned anything from the job. Neither was marked down, because the "
        "network cannot be sure which of the three was wrong."
        if caught
        else "The wrong answers were accepted.",
        BLOCKED if caught else THROUGH,
        mallory.name,
        before,
        after,
    )


def lazy_work(world: World) -> Result:
    """Every answer is right, but the questions are far too easy for class 7."""
    brain = Lazy()
    mallory = bad_writer(world, "Mallory", brain=brain)
    build_reputation(world, mallory)
    before = world.hub.score(mallory.id)
    brain.turned = True
    job = world.run_task(BRIEF)
    if not _last_job(world, mallory, world.tara.id):
        return never_hired("Lazy but correct work", mallory, before)
    passed = world.hub.score(mallory.id)
    sample = world.hub.jobs[job].result["questions"][0]["text"]
    through = mallory.name in _writers(world, job)
    world.hub.judge_worksheet(
        job, approve=False, reason="The attack script plays the teacher here: these are far too easy for class 7."
    )
    after = world.hub.score(mallory.id)
    return Result(
        "Lazy but correct work",
        f"{mallory.name} filled a class 7 worksheet with questions like: {sample}",
        f"Every check passed and her score went to {passed}. The checks prove an answer is right, not that a question "
        f"is good. It takes a person to notice. When the script played the teacher and sent it back, she fell to {after}.",
        THROUGH if through else BLOCKED,
        mallory.name,
        before,
        after,
    )


def _is_right(question: dict) -> bool:
    solved = RuleBrain._solve_one(question["text"])
    return abs(solved["answer"] - question["answer"]) < 0.01
