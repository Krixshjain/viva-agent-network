"""The hosted demo: visitors can use the controls, but cannot flood it or break it for the next person."""

import time

import pytest
from fastapi.testclient import TestClient

from viva import server
from viva.hub import Hub
from viva.server import Runner, create_app
from viva.world import World


@pytest.fixture
def runner():
    runner = Runner(lambda: World(Hub()), {})
    runner.world.add_honest_agents()
    runner.doing = ""
    runner.start()
    return runner


def site(runner, public):
    return TestClient(create_app(runner, "secret-key", public), base_url="http://localhost")


def wait(runner):
    for _ in range(200):
        if not runner.doing:
            return
        time.sleep(0.05)
    raise AssertionError("still busy")


def test_visitors_can_act_only_in_a_public_demo(runner):
    assert site(runner, public=False).post("/person/stop_all", json={}).status_code == 403
    assert site(runner, public=True).post("/person/stop_all", json={}).status_code == 200


def test_start_fresh_repairs_a_stopped_network(runner):
    web = site(runner, public=True)
    web.post("/person/stop_all", json={})
    web.post("/person/start_fresh", json={})
    wait(runner)
    state = web.get("/state").json()
    assert state["run"] == 2 and not state["halted"] and not state["results"]
    assert len(state["agents"]) == 5 and all(a["score"] > 0 for a in state["agents"])


def test_one_job_at_a_time(runner):
    runner.doing = "Working"
    assert site(runner, public=True).post("/person/task", json={"brief": "x"}).status_code == 409


def test_a_public_demo_has_an_hourly_limit(runner, monkeypatch):
    monkeypatch.setattr(server, "PUBLIC_RUNS_PER_HOUR", 2)
    web = site(runner, public=True)
    codes = []
    for _ in range(3):
        codes.append(web.post("/person/task", json={"brief": ""}).status_code)
        wait(runner)
    assert codes == [200, 200, 429]
