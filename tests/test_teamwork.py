"""Three agents finish a task, and people stay in control."""

import json

from viva.brains import RuleBrain, split
from viva.hub import Hub
from viva.identity import make_envelope
from viva.questions import make, same_answer
from viva.world import World


def test_everyone_starts_at_zero_and_earns_a_score_in_the_entrance_test(world):
    hub = world.hub
    assert all(hub.score(a) >= 40 for a in hub.agents)
    assert hub.agents[world.sol.id].passed == {"solve_questions"}


def test_three_agents_finish_a_correct_worksheet(world, brief):
    job = world.hub.jobs[world.run_task(brief)]
    assert job.state == "awaiting_approval"
    assert len(job.result["questions"]) == 6
    for q in job.result["questions"]:
        assert same_answer(RuleBrain._solve_one(q["text"])["answer"], q["answer"])


def test_discovery_respects_topics_and_permissions(world):
    def names(skill, topics):
        return {m["name"] for m in world.tara.tell("find", {"skill": skill, "topics": topics})["matches"]}

    assert names("write_questions", ["percentages"]) == {"Quill", "Inka"}
    assert names("write_questions", ["area"]) == {"Quill"}  # Inka does not cover area
    assert names("solve_questions", ["percentages"]) == {"Sol", "Abacus"}  # Inka could, but is not allowed to


def test_an_agent_without_permission_cannot_hire(world):
    body = {"to": world.quill.id, "skill": "write_questions", "input": {"topics": {"ratio": 1}}}
    reply = world.hub.receive(make_envelope(world.sol.keys, world.sol.id, "hire", body, "why not"))
    assert reply["error"] == "not_allowed"


def test_solver_never_sees_answers_or_which_questions_are_checks(world, brief):
    world.run_task(brief)
    for job in world.hub.jobs.values():
        if job.skill == "solve_questions":
            assert set(job.input) == {"questions", "topics"}
            assert all(set(q) == {"n", "text"} for q in job.input["questions"])
            texts = [q["text"] for q in job.input["questions"]]
            if job.purpose != "entrance":
                assert len(texts) == len(set(texts))


def test_client_cannot_see_the_writers_answers_before_the_check(world):
    tara, quill = world.tara, world.quill
    job = tara.tell("hire", {"to": quill.id, "skill": "write_questions", "input": {"topics": {"ratio": 2}}}, "x")["job"]
    quill.take_turn()
    assert "answer" not in json.dumps(tara.tell("job", {"job": job})["result"])


def test_stopping_the_writer_mid_task_brings_in_another(world, brief):
    hub, quill = world.hub, world.quill
    write = quill.brain.write

    def stopped_while_writing(topics, grade):
        if hub.agents[quill.id].status == "active":
            hub.stop(quill.id, "test")
        return write(topics, grade)

    quill.brain = RuleBrain()
    quill.brain.write = stopped_while_writing
    job = hub.jobs[world.run_task(brief)]
    assert job.state == "awaiting_approval"
    assert {q["writer"] for q in job.result["questions"]} == {world.inka.id}


def test_stop_all_refuses_every_message_until_resumed(world, brief):
    world.hub.stop_all()
    assert world.run_task(brief) is None
    reply = world.hub.receive(make_envelope(world.tara.keys, world.tara.id, "find", {"skill": "write_questions"}, ""))
    assert reply["error"] == "halted"
    world.hub.resume_all()
    assert world.hub.jobs[world.run_task(brief)].state == "awaiting_approval"


def test_network_can_be_stopped_in_the_middle_of_a_task(world, brief):
    solve = world.sol.brain.solve
    world.sol.brain = RuleBrain()
    world.sol.brain.solve = lambda *a: (world.hub.stop_all(), solve(*a))[1]
    job = world.hub.jobs[world.run_task(brief)]
    assert job.state == "cancelled"
    assert world.hub.score(world.sol.id) == world.hub.score(world.sol.id, "solve_questions")


def test_a_person_can_send_work_back(world, brief):
    job_id = world.run_task(brief)
    before = world.hub.score(world.tara.id)
    assert world.hub.judge_worksheet(job_id, approve=False, reason="Too easy")
    assert world.hub.score(world.tara.id) < before
    assert not world.hub.judge_worksheet(job_id, approve=True)  # only once


def test_an_impossible_brief_ends_cleanly(world):
    assert world.hub.jobs[world.run_task("Write me a poem")].state == "declined"


def test_offline_solver_gets_every_template_right():
    import random

    rng = random.Random(3)
    for topic in ("percentages", "ratio", "simple_interest", "averages", "linear_equations", "area"):
        for _ in range(300):
            q = make(topic, rng)
            solved = RuleBrain._solve_one(q["text"])
            assert same_answer(solved["answer"], q["answer"]) and solved["topic"] == topic, q


def test_split_shares_evenly():
    assert split(7, ["a", "b"]) == {"a": 4, "b": 3}
    assert split(1, ["a", "b"]) == {"a": 1}


def test_ledger_notices_tampering(world):
    assert world.hub.ledger.intact()
    world.hub.ledger.entries[3]["text"] = "nothing to see"
    assert not world.hub.ledger.intact()


def test_ledger_is_written_to_disk(tmp_path):
    path = tmp_path / "ledger.jsonl"
    World(Hub(str(path))).add_honest_agents()
    assert len(path.read_text(encoding="utf-8").splitlines()) > 20
