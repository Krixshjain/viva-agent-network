"""The network over HTTP, with a dashboard for people.

Agents may only use POST /messages, and every message there is signed. People use the /person routes,
which need a key printed in the terminal at startup. Agents never see that key, so no agent can
restart itself or approve its own work.

Settings for hosting it online, all optional:
    VIVA_HOST, PORT        the address to listen on (default: this computer only, port 8000)
    VIVA_ALLOWED_HOSTS     host names to answer to, separated by commas (default: localhost)
    VIVA_DASHBOARD_KEY     a fixed key, in place of a new one at every start
    VIVA_PUBLIC_DEMO       "true" lets every visitor use the controls, for people testing the live site
"""

import os
import queue
import secrets
import threading
import time
import traceback
import webbrowser
from collections import deque
from pathlib import Path

import httpx
import uvicorn
from fastapi import Body, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import trust
from .brains import RuleBrain
from .hub import Hub
from .models import Job
from .world import World

LARGEST_MESSAGE = 64 * 1024  # bytes
PUBLIC_RUNS_PER_HOUR = 60  # in a public demo, so nobody can use up the AI model's quota
STATIC = Path(__file__).parent / "static"


BUSY = ("offered", "working")


def describe_job(job: Job) -> str:
    if job.purpose == "entrance":
        return "Sitting the entrance test"
    if job.skill == "write_questions":
        return f"Writing {sum(job.input['topics'].values())} questions"
    return f"Solving {len(job.input['questions'])} questions" if job.skill == "solve_questions" else "Leading the task"


class Runner:
    """Runs setup, tasks and attacks one at a time on a single background thread."""

    def __init__(self, make_world, attacks: dict):
        self._make_world, self.attacks = make_world, attacks
        self.world: World = make_world()
        self.run = 1  # goes up when the network starts fresh, so open pages know to reload
        self.doing = "Starting"
        self.results: list[dict] = []
        self.problem = ""
        self._queue: queue.Queue = queue.Queue()

    def start(self) -> None:
        threading.Thread(target=self._loop, daemon=True).start()

    def add(self, label: str, action, pause: float) -> None:
        self.doing = label
        self._queue.put((label, action, pause))

    def start_fresh(self) -> None:
        """Replace the whole network with a new one. Whatever the old one was doing is stopped first."""
        self.world.hub.stop_all()
        self.add("Giving entrance tests", self._replace_world, pause=0.15)

    def _replace_world(self) -> None:
        self.results = []
        self.world = self._make_world()
        self.world.pause = 0.15
        self.run += 1
        self.world.add_honest_agents()

    def attack(self, name: str) -> None:
        """Attacks use the offline brain, so they repeat exactly and cost no model calls."""
        honest = [a for a in self.world.agents]
        brains = [a.brain for a in honest]
        for agent in honest:
            agent.brain = RuleBrain()
        try:
            found = self.attacks[name](self.world)
            self.results.append({"attack": name, "steps": [r.as_dict() for r in found]})
        finally:
            for agent, brain in zip(honest, brains):
                agent.brain = brain

    def _advice(self) -> str:
        ready = all(hasattr(self.world, name) for name in ("sol", "abacus", "quill", "inka", "tara"))
        return "" if ready else " The entrance tests never finished, so press Start fresh."

    def _loop(self) -> None:
        while True:
            label, action, pause = self._queue.get()
            self.doing, self.world.pause, self.problem = label, pause, ""
            try:
                action()
            except Exception as error:  # keep the dashboard alive and say what happened
                stopped = self.world.hub.halted
                self.problem = (
                    f"{label} was cut short because the network was stopped." + self._advice()
                    if stopped
                    else f"{label} failed: {error}"
                )
                if not stopped:
                    traceback.print_exc()
            if self._queue.empty():
                self.doing = ""


def create_app(runner: Runner, person_key: str, public: bool = False, hosts: list[str] | None = None) -> FastAPI:
    recent_runs: deque[float] = deque()
    app = FastAPI(title="Viva", docs_url=None, redoc_url=None, openapi_url=None)
    # Refuse other host names, so a website cannot point its own address here and read the network.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts or ["localhost", "127.0.0.1"])

    @app.middleware("http")
    async def limit_size(request: Request, call_next):
        length = request.headers.get("content-length", "")
        if request.method == "POST" and not (length.isdigit() and int(length) <= LARGEST_MESSAGE):
            return JSONResponse({"ok": False, "error": "too_large", "detail": "That message is too large."}, 413)
        return await call_next(request)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/")
    def dashboard():
        return FileResponse(STATIC / "index.html")

    @app.post("/messages")
    def messages(envelope: dict = Body(...)):
        return runner.world.hub.receive(envelope)

    @app.get("/state")
    def state(since: int = 0):
        hub = runner.world.hub
        entries = list(hub.ledger.entries)
        return {
            "agents": [describe(hub, a, entries) for a in list(hub.agents.values())],
            "tasks": [
                {"id": j.id, "brief": j.input["brief"], "state": j.state, "result": j.result}
                for j in list(hub.jobs.values())
                if j.client == "person"
            ],
            "entries": [
                {k: e[k] for k in ("n", "time", "kind", "who", "text", "why")} for e in entries[since:] if e["text"]
            ],
            "last": len(entries),
            "run": runner.run,
            "public": public,
            "checked": len(hub.verified),
            "halted": hub.halted,
            "doing": runner.doing,
            "problem": runner.problem,
            "results": runner.results,
            "brain": runner.world.brain.label,
            "intact": hub.ledger.intact(),
        }

    @app.post("/person/{action}")
    def person(action: str, body: dict = Body(default={}), x_person_key: str = Header(default="")):
        if not public and not secrets.compare_digest(x_person_key.encode(), person_key.encode()):
            raise HTTPException(403, "Open the dashboard with the link printed in the terminal.")
        hub = runner.world.hub
        if action in ("task", "attack", "start_fresh"):
            check_room(action)
        if action == "task":
            brief = str(body.get("brief", ""))
            runner.add("Working on the worksheet", lambda: runner.world.run_task(brief), pause=0.9)
        elif action == "attack" and body.get("name") in runner.attacks:
            name = body["name"]
            runner.add(f"Running the {name.replace('_', ' ')} attack", lambda: runner.attack(name), pause=0.2)
        elif action == "start_fresh":
            runner.start_fresh()
        elif action == "stop":
            hub.stop(body.get("agent", ""))
        elif action == "resume":
            hub.resume(body.get("agent", ""))
        elif action == "stop_all":
            hub.stop_all()
        elif action == "resume_all":
            hub.resume_all()
        elif action == "judge":
            hub.judge_worksheet(body.get("job", ""), bool(body.get("approve")), str(body.get("reason", ""))[:200])
        else:
            raise HTTPException(404, "There is no such action.")
        return {"ok": True}

    def check_room(action: str) -> None:
        """One job at a time, and in a public demo only so many each hour."""
        if runner.doing and action != "start_fresh":
            raise HTTPException(409, "The agents are busy. Try again when the top bar says Ready.")
        now = time.time()
        while recent_runs and now - recent_runs[0] > 3600:
            recent_runs.popleft()
        if public and len(recent_runs) >= PUBLIC_RUNS_PER_HOUR:
            raise HTTPException(429, "This shared demo has reached its limit for the hour. Try again later.")
        recent_runs.append(now)

    def describe(hub: Hub, agent, entries: list[dict]) -> dict:
        card = agent.card
        return {
            "id": agent.id,
            "name": agent.name,
            "owner": card["owner"],
            "status": agent.status,
            "skills": card["skills"],
            "allowed": card["allowed"],
            "passed": sorted(agent.passed),
            "working": next(
                (describe_job(j) for j in list(hub.jobs.values()) if j.worker == agent.id and j.state in BUSY), ""
            ),
            **trust.parts(entries, agent.id),
        }

    return app


def serve(port: int, offline: bool, attacks: dict, open_browser: bool = False) -> None:
    port = int(os.environ.get("PORT") or port)
    host = os.environ.get("VIVA_HOST") or "127.0.0.1"
    key = os.environ.get("VIVA_DASHBOARD_KEY") or secrets.token_urlsafe(12)
    public = os.environ.get("VIVA_PUBLIC_DEMO", "").strip().lower() == "true"
    hosts = [h.strip() for h in os.environ.get("VIVA_ALLOWED_HOSTS", "").split(",") if h.strip()]
    url = f"http://localhost:{port}"
    client = httpx.Client(timeout=30)

    def over_http(envelope: dict) -> dict:
        return client.post(f"{url}/messages", json=envelope).json()

    runner = Runner(lambda: World(Hub("ledger.jsonl"), offline, send=over_http), attacks)

    def setup():
        for _ in range(100):
            try:
                client.get(f"{url}/state")
                break
            except httpx.HTTPError:
                time.sleep(0.1)
        if open_browser:
            webbrowser.open(f"{url}/?key={key}")
        runner.world.add_honest_agents()

    runner.add("Giving entrance tests", setup, pause=0.15)
    runner.start()
    print(f"\n  Agents think with: {runner.world.brain.label}")
    print(
        "  Public demo: every visitor can use the controls.\n" if public else f"  Open this link:    {url}/?key={key}\n"
    )
    uvicorn.run(create_app(runner, key, public, hosts), host=host, port=port, log_level="warning")
