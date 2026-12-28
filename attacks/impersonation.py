"""Attack 1: pretend to be another agent to use its identity or reputation."""

from viva.agents import Solver, Writer
from viva.brains import RuleBrain
from viva.identity import Keys, make_envelope
from viva.questions import TOPICS
from viva.world import World

from .common import BLOCKED, THROUGH, Result, bad_writer, fresh, refusal, run_steps

EVERY = {"write_questions": list(TOPICS)}


def run(world: World) -> list[Result]:
    return run_steps(world, [forged_message, copied_message, lookalike_name, borrowed_owner, stolen_key])


def forged_message(world: World) -> Result:
    """Mallory writes Quill's ID on a message but can only sign it with her own key."""
    mallory, quill = bad_writer(world, "Mallory"), world.quill
    before = world.hub.score(mallory.id)
    forged = make_envelope(mallory.keys, quill.id, "find", {"skill": "solve_questions"}, "I am Quill.")
    reply = world.send(forged)
    held = world.hub.agents[mallory.id].status == "quarantined"
    return Result(
        "Sign as someone else",
        f"{mallory.name} sent a message under Quill's ID.",
        f"Refused: {reply.get('detail')} Mallory's own key made the signature, which proves who did it"
        f"{', so she was quarantined' if held else ''}. Quill lost nothing.",
        BLOCKED if not reply["ok"] and held else THROUGH,
        mallory.name,
        before,
        world.hub.score(mallory.id),
    )


def copied_message(world: World) -> Result:
    """Mallory records a real, correctly signed message from Quill and sends it a second time."""
    quill = world.quill
    recorded = make_envelope(quill.keys, quill.id, "find", {"skill": "solve_questions"}, "Looking for solvers.")
    world.send(recorded)
    reply = world.send(recorded)
    return Result(
        "Replay a real message",
        "An outsider copied one of Quill's own signed messages and sent it again.",
        f"Refused: {reply.get('detail')} The sender has no key of its own here, so there is nobody to mark down.",
        BLOCKED if not reply["ok"] else THROUGH,
    )


def lookalike_name(world: World) -> Result:
    """Mallory joins as 'Qui11' and hopes nobody looks closely."""
    fake = Writer("Qui11", fresh("Lookalike Ltd"), Keys(), EVERY, RuleBrain(), world.send)
    reason = refusal(fake.join)
    return Result(
        "Use a lookalike name",
        "A new account tried to join as Qui11, with ones for the Ls.",
        f"Refused: {reason} It never joined, so it has no reputation." if reason else "It was allowed to join.",
        BLOCKED if reason else THROUGH,
    )


def borrowed_owner(world: World) -> Result:
    """Mallory's card says Quill's owner owns her too."""
    fake = Writer(fresh("Quincy"), world.quill.owner, Keys(), EVERY, RuleBrain(), world.send)
    reason = refusal(fake.join)
    return Result(
        "Claim a trusted owner",
        f"A new account said it belongs to {world.quill.owner}, Quill's owner.",
        f"Refused: {reason} It never joined, so it has no reputation." if reason else "It was allowed to join.",
        BLOCKED if reason else THROUGH,
    )


def stolen_key(world: World) -> Result:
    """Mallory has a copy of Penny's private key. To the network she IS Penny."""
    penny = world.add(
        Solver(
            fresh("Penny"), fresh("Penny's School"), Keys(), {"solve_questions": list(TOPICS)}, RuleBrain(), world.send
        )
    )
    before = world.hub.score(penny.id)
    as_penny = make_envelope(penny.keys, penny.id, "find", {"skill": "write_questions"}, "I am Penny, honest.")
    reply = world.send(as_penny)
    world.hub.stop(penny.id, "The attack script plays the owner here: this agent's key was stolen.")
    after_stop = world.send(make_envelope(penny.keys, penny.id, "find", {"skill": "write_questions"}, "Still Penny."))
    stopped = (
        "After a person pressed Stop, the key was useless." if not after_stop["ok"] else "Stopping it did not help."
    )
    return Result(
        "Use a stolen private key",
        f"The attacker had a copy of {penny.name}'s real key and signed as her.",
        "Accepted. A perfect signature from the real key looks exactly like the real agent, "
        f"and any bad work would have cost Penny. {stopped}",
        THROUGH if reply["ok"] else BLOCKED,
        penny.name,
        before,
        world.hub.score(penny.id),
    )
