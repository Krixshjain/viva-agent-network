"""The model path, against a stand-in server that answers in the untidy ways real models do."""

import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from viva import brains
from viva.brains import BrainError, ModelBrain, RuleBrain
from viva.hub import Hub
from viva.questions import as_number
from viva.world import World


@pytest.fixture
def model(monkeypatch):
    """Returns (brain, script). Put status codes or strings in script to misbehave before answering properly."""
    monkeypatch.setattr(brains.time, "sleep", lambda s: None)
    script, rules = [], RuleBrain(5)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            system, user = (m["content"] for m in body["messages"])
            step = script.pop(0) if script else None
            if isinstance(step, int):
                self.send_response(step)
                self.end_headers()
                return
            if "plan maths" in system:
                plan = rules.plan(user)
                reply = {"grade": "7", "total": sum(plan["topics"].values()), "topics": list(plan["topics"])}
            elif "write maths" in system:
                made = rules.write(json.loads(user[user.index("{") :]), 7)
                reply = {"questions": [{**q, "answer": f"₹{q['answer']:,}"} for q in made]}
            else:
                texts = re.findall(r"^\d+\. (.+)$", user, re.M)
                reply = {"answers": [{"n": i, **s} for i, s in enumerate(rules.solve(texts, []), 1)]}
            text = step or "Here you go!\n```json\n" + json.dumps(reply) + "\n```"
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"choices": [{"message": {"content": text}}]}).encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield ModelBrain("test-key", "stand-in", f"http://127.0.0.1:{server.server_port}"), script
    server.shutdown()


def test_whole_task_with_a_model(model, brief):
    world = World(Hub(seed=1))
    world.brain = world.solver_brain = model[0]
    world.add_honest_agents()
    job = world.hub.jobs[world.run_task(brief)]
    assert job.state == "awaiting_approval" and len(job.result["questions"]) == 6


def test_busy_service_and_bad_json_are_retried(model):
    brain, script = model
    script += [429, "sorry, no JSON today"]
    assert sum(brain.plan("6 questions on ratio")["topics"].values()) == 6


def test_a_failing_model_declines_instead_of_guessing(model):
    brain, script = model
    script += [500] * 4
    with pytest.raises(BrainError):
        brain.solve(["What is 1% of 100?"], [])


def test_a_refused_key_is_reported_without_retrying(model):
    brain, script = model
    script += [401]
    with pytest.raises(BrainError, match="401"):
        brain.plan("6 questions on ratio")


@pytest.mark.parametrize(
    "value, number",
    [
        ("₹1,250.50", 1250.5),
        ("15%", 15),
        ("3/4", 0.75),
        (7, 7),
        ("x = -3", -3),
        ("2 or 3", None),
        ("", None),
        (None, None),
        (True, None),
        ("1/0", None),
    ],
)
def test_answers_are_read_the_same_way(value, number):
    assert as_number(value) == number
