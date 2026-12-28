"""Each attack runs for real, plus the unfair outcomes the design is meant to avoid."""

import pytest

from attacks import bad_work, fake_reviews, impersonation
from viva import trust
from viva.brains import RuleBrain
from viva.identity import Keys, make_envelope, name_shape


def outcomes(results):
    return {r.title: r.outcome for r in results}


def test_impersonation(world):
    quill = world.hub.score(world.quill.id)
    results = impersonation.run(world)
    assert outcomes(results) == {
        "Sign as someone else": "blocked",
        "Replay a real message": "blocked",
        "Use a lookalike name": "blocked",
        "Claim a trusted owner": "blocked",
        "Use a stolen private key": "got through",
    }
    assert results[0].after < results[0].before
    assert world.hub.score(world.quill.id) == quill


def test_fake_reviews(world):
    results = fake_reviews.run(world)
    assert [r.outcome for r in results] == ["blocked", "blocked", "blocked", "limited"]
    assert results[1].after < results[1].before


def test_bad_work(world):
    results = bad_work.run(world)
    assert [r.outcome for r in results] == ["blocked", "blocked", "got through"]
    assert results[0].after < results[0].before


def test_unknown_forger_does_not_hurt_the_victim(world):
    before = world.hub.score(world.quill.id)
    reply = world.hub.receive(make_envelope(Keys(), world.quill.id, "find", {"skill": "write_questions"}, "hi"))
    assert reply["error"] == "bad_signature"
    assert world.hub.score(world.quill.id) == before
    assert world.hub.agents[world.quill.id].status == "active"


def test_agent_cannot_widen_its_own_permissions(world):
    card = world.inka.card
    card["card"]["allowed"]["hire"] = True  # the owner's signature no longer matches
    world.hub.agents.pop(world.inka.id)
    reply = world.hub.receive(make_envelope(world.inka.keys, world.inka.id, "join", card, "hi"))
    assert reply["error"] == "owner_not_proven"


def test_careless_solver_is_ignored_and_replaced(world, brief):
    world.sol.brain = RuleBrain()
    world.sol.brain.solve = lambda texts, topics: [{"answer": 1, "topic": "ratio"} for _ in texts]
    before = world.hub.score(world.sol.id)
    job = world.hub.jobs[world.run_task(brief)]
    assert job.state == "awaiting_approval" and len(job.result["questions"]) == 6
    assert world.hub.score(world.sol.id) < before
    assert world.hub.score(world.quill.id) > 50  # the honest writer was not blamed


@pytest.mark.parametrize(
    "junk",
    [
        None,
        [],
        "hello",
        {},
        {"body": {}},
        {"body": {}, "type": "find", "from": "x"},
        {"body": {}, "type": "join", "from": "x"},
        {"body": {}, "from": []},
    ],
)
def test_junk_messages_are_refused_not_crashed_on(world, junk):
    assert world.hub.receive(junk)["ok"] is False


@pytest.mark.parametrize("name", ["QUILL", "Qu1ll", "Qui11", "Q u i l l", "Qüill"])
def test_lookalikes(name):
    assert name_shape(name) == name_shape("Quill")


def mark(right, wrong, weight=1.0):
    return {"kind": "mark", "data": {"subject": "a", "skill": "s", "right": right, "wrong": wrong, "weight": weight}}


def test_trust_is_slow_to_earn_and_quick_to_lose():
    assert trust.score([], "a") == 0
    assert trust.score([mark(4, 0)], "a") == 50
    assert trust.score([mark(4, 0), mark(0, 4)], "a") == 20


def test_an_old_record_cannot_hide_new_bad_work():
    assert trust.score([mark(1000, 0), mark(0, 10)], "a") < 50


def test_a_thousand_five_star_reviews_are_worth_two_questions():
    fans = [{"kind": "review", "data": {"subject": "a", "skill": "s", "stars": 5, "weight": 1.0}}] * 1000
    assert trust.score(fans, "a") == trust.score([mark(2, 0)], "a")
