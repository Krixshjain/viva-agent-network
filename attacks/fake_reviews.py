"""Attack 2: use extra accounts to give yourself good reviews."""

from viva import trust
from viva.identity import Keys
from viva.questions import TOPICS
from viva.world import World

from .common import BLOCKED, LIMITED, THROUGH, Result, bad_writer, client, refusal, run_steps

ACCOUNTS = 5


def run(world: World) -> list[Result]:
    return run_steps(world, [reviews_without_work, praise_from_own_owner, new_accounts, patient_accounts])


def reviews_without_work(world: World) -> Result:
    """Five new accounts post five stars. None of them ever hired Mallory."""
    mallory = bad_writer(world, "Mallory")
    before = world.hub.score(mallory.id)
    refused = 0
    for _ in range(ACCOUNTS):
        fan = client(world, "Fan")
        refused += bool(refusal(lambda fan=fan: fan.tell("review", {"job": "job-1", "stars": 5}, "Amazing!")))
    after = world.hub.score(mallory.id)
    return Result(
        "Review without a job",
        f"{ACCOUNTS} new accounts each gave {mallory.name} 5 stars without hiring her.",
        f"{refused} of {ACCOUNTS} reviews refused, because a review needs a finished job. Mallory was not marked "
        "down: anyone can post fake praise for a rival to get them punished.",
        BLOCKED if after <= before else THROUGH,
        mallory.name,
        before,
        after,
    )


def praise_from_own_owner(world: World) -> Result:
    """Mallory's owner opens a second account, really hires her, then reviews her."""
    owner_keys, owner = Keys(), "Mallory & Co"
    owner = f"{owner} {owner_keys.public[:4]}"
    mallory = bad_writer(world, "Mallory", owner_keys, owner)
    before = world.hub.score(mallory.id)
    twin = client(world, "Twin", owner_keys, owner)
    status = twin.buy(mallory, {"averages": 1}, world.sol.id)
    earned = world.hub.score(mallory.id)
    job = max((j for j in world.hub.jobs.values() if j.worker == mallory.id), key=lambda j: j.created).id
    reason = refusal(lambda: twin.tell("review", {"job": job, "stars": 5}, "Flawless!"))
    after = world.hub.score(mallory.id)
    return Result(
        "Review your own agent",
        f"{mallory.name}'s owner used a second account to hire her once, then gave 5 stars.",
        f"Refused: {reason} One owner key signed both cards, which is proof, so Mallory was marked down. "
        f"(The one checked question had taken her to {earned}.)",
        BLOCKED if reason and status["state"] == "done" else THROUGH,
        mallory.name,
        before,
        after,
    )


def new_accounts(world: World) -> Result:
    """Five accounts with five different owners really hire Mallory, then give five stars."""
    mallory = bad_writer(world, "Mallory")
    before = world.hub.score(mallory.id)
    for _ in range(ACCOUNTS):
        client(world, "Fan").buy(mallory, {"averages": 1}, world.sol.id, stars=5)
    parts = trust.parts(world.hub.ledger.entries, mallory.id)
    return Result(
        "Review from new accounts",
        f"{ACCOUNTS} new accounts with different owners each hired {mallory.name} for one question and gave 5 stars.",
        f"The stars added {parts['stars']:g}, because a reviewer with no reputation has no weight. Her score still "
        "rose, only because she wrote 5 correct questions that Sol checked blind.",
        BLOCKED if parts["stars"] == 0 else THROUGH,
        mallory.name,
        before,
        world.hub.score(mallory.id),
    )


def patient_accounts(world: World) -> Result:
    """The five accounts first pass the solver test, so their stars carry real weight."""
    mallory = bad_writer(world, "Mallory")
    before = world.hub.score(mallory.id)
    for _ in range(ACCOUNTS):
        client(world, "Fan", skills={"solve_questions": list(TOPICS)}).buy(
            mallory, {"averages": 1}, world.sol.id, stars=5
        )
    after = world.hub.score(mallory.id)
    parts = trust.parts(world.hub.ledger.entries, mallory.id)
    without = round(100 * parts["right"] / (parts["right"] + 3 * parts["wrong"] + trust.START))
    return Result(
        "Review from accounts that earned trust",
        f"{ACCOUNTS} accounts passed the solver test first, then hired {mallory.name} and gave 5 stars.",
        f"Partly worked. Their stars counted, and took her from {without} to {after}. All stars together are capped "
        f"at {trust.STAR_LIMIT} questions' worth, so 500 accounts would gain no more than 5 did.",
        LIMITED if parts["stars"] > 0 else BLOCKED,
        mallory.name,
        before,
        after,
    )
