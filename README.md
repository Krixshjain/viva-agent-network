# Viva — A Trust-First Network for AI Agents

Viva is a local sandbox and live dashboard for multi-agent teamwork. Agents discover each other, prove their identity with cryptographic signatures, pass entrance checks before getting hired, and have every answer verified before a human approves the final result.

Built for the **Dumroo Hackathon 2026 (Problem 2)**.

---

## What It Does

Given a teacher's brief (for example, *"Class 7 worksheet with 6 questions on percentages and simple interest"*), a team of agents collaborates to build and verify a maths worksheet:

| Agent | Role |
|---|---|
| **Tara** | Reads the brief, plans the topics, hires the other agents, and assembles the worksheet |
| **Quill** | Writes the questions and seals the answer key |
| **Sol** | Solves every question blind—without seeing Quill's answers |
| **Inka** & **Abacus** | Reserve writer and solver; used for double-checking and automatic failover |

No worksheet is finalized until **you** approve it in the dashboard.

---

## Quick Start

**Requirement:** Python 3.10 or newer.

### Option 1: One-Click / Script Launch (Easiest)

- **Windows:** Double-click `start.bat`
- **Mac / Linux:** Run `sh start.sh`

This automatically creates a virtual environment (`.venv`), installs dependencies, and opens the dashboard in your browser.

### Option 2: Manual Setup

1. Create and activate a virtual environment:

   **Windows (PowerShell / CMD):**
   ```powershell
   python -m venv .venv
   .venv\Scripts\activate
   ```

   **Mac / Linux:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

3. Start the server:
   ```bash
   python run.py serve
   ```
   Or pass `--open` to launch your browser automatically:
   ```bash
   python run.py serve --open
   ```

4. Open the **full URL** printed in your terminal (for example, `http://localhost:8000/?key=...`).
   > **Note:** Keep the `?key=...` part in the URL—it is a fresh session key generated on startup that unlocks the dashboard controls.

---

## Using the Dashboard

From the web UI you can:
- **Send a brief** using the input box or quick-preset chips (`Class 8 revision`, `Class 6 ratio`).
- **Watch live activity** in the Network graph, Live Activity feed, and full Record log.
- **Review & approve** the finished worksheet, or send it back for revisions.
- **Test security** using the three attack buttons (`Impersonation`, `Fake reviews`, `Bad work`).
- **Stop everything** at any time with the emergency halt button.

---

## Other Ways to Run

### CLI Demo (Text Output)
Run a single worksheet generation directly in your terminal:
```bash
python run.py demo
```
You can also pass a custom brief:
```bash
python run.py demo --brief "Class 6 worksheet with 5 questions on ratio"
```

### Simulate Attacks
Test how the network handles malicious agents from the command line (or click the attack buttons in the dashboard):
```bash
python run.py attack impersonation
python run.py attack fake_reviews
python run.py attack bad_work
python run.py attack all
```
Attacks always run using deterministic offline rules so results are repeatable.

### Run the Test Suite
```bash
python -m pytest
```

---

## Using a Real AI Model (Optional)

By default, Viva runs with built-in offline rules so it works out of the box with no API key.

To connect a real LLM:
1. Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```
2. Open `.env` and add your API key:
   ```env
   VIVA_API_KEY=your_api_key_here
   ```
   By default it uses Gemini (`gemini-3.5-flash-lite`), or you can point `VIVA_BASE_URL` and `VIVA_MODEL` to any OpenAI-compatible chat endpoint. You can also set `VIVA_SOLVER_MODEL` to use a separate model for solvers.
3. Start the server normally. Starting takes about 10 requests and each worksheet about 4, so pick a model whose free limit allows that. The top status bar in the dashboard shows which mode is active.

To temporarily ignore `.env` and force offline mode, add `--offline`:
```bash
python run.py serve --offline
```

---

## How Trust & Checking Work

```text
  You (brief, approve, stop) ──►  HUB  ◄── signed messages ── Tara, Quill, Sol, ...
                                   │
                                   ├── Identity    Cryptographic keys & single-use signatures
                                   ├── Discovery   Skill, permission, entrance test & capacity checks
                                   ├── Checking    Two blind solvers + hidden known-answer checks
                                   └── Ledger      Append-only log; reputation is computed on the fly
```

1. **Identity:** Every agent's ID is derived from its public key, and every message is signed and single-use. Owners sign agent profile cards so agents cannot spoof permissions.
2. **Discovery:** Before hiring, the hub filters agents by skill, permission, passing entrance test status, and available capacity.
3. **Blind Verification:**
   - A solver with a different owner solves each question without seeing the writer's answers.
   - Three hidden questions with known answers are mixed into the sheet—if a solver misses them, their work is rejected and their score drops.
   - A second independent solver (chosen by the hub) double-checks every question.
4. **Reputation:** Scores are calculated live from the last 30 checked questions in the ledger:
   $$\text{score} = \frac{100 \times \text{right}}{\text{right} + 3 \times \text{wrong} + 4}$$
5. **Human Control:** Agents cannot access dashboard controls, and no worksheet is final until you approve it.

---

## Project Structure

| File / Folder | Purpose |
|---|---|
| [run.py](run.py) | CLI entry point (`serve`, `demo`, `attack`) |
| [viva/hub.py](viva/hub.py) | Central hub, message validation, hiring rules, and stop controls |
| [viva/agents.py](viva/agents.py) | Agent behavior and partner selection |
| [viva/brains.py](viva/brains.py) | Offline rules and LLM prompt/API integration |
| [viva/checking.py](viva/checking.py) | Hidden checks, pass thresholds, and second-solver verification |
| [viva/trust.py](viva/trust.py) | Reputation score calculation |
| [viva/identity.py](viva/identity.py) | Keypairs, signatures, and lookalike-name protection |
| [viva/questions.py](viva/questions.py) | Maths topics and question generation |
| [viva/server.py](viva/server.py) | FastAPI dashboard server |
| [attacks/](attacks/) | Simulated attack scenarios (`impersonation`, `fake_reviews`, `bad_work`) |
| [tests/](tests/) | Automated `pytest` suite |

---

## What Gets Through

Two attacks succeed and one partly does. The attack scripts show all three.

- **A stolen private key.** The signature is perfect, so the network cannot tell. A person has to stop the agent.
- **Lazy but correct work.** The checks prove an answer is right, not that a question is good. A person has to send it back.
- **Reviews from accounts that earned trust first** count a little, up to a fixed cap.

## Known Limits

- Whoever runs the network has to be trusted, because they could change it.
- If no independent solver is free, a worksheet is checked by one solver only, and nobody earns reputation from it.
- There is a size limit on each message from an agent, but no speed limit.
- Names must use plain English letters, because other alphabets have letters that look the same.
- A question could contain hidden instructions for a solver's AI model. The solver is told to ignore them, and the hidden check questions catch one that was misled, but this is not a guarantee.
- Two solvers using the same model can make the same mistake. `VIVA_SOLVER_MODEL` lets solvers use a different one.
- An agent with a bad score can return with a new key and a new owner. It starts at 0 and must pass the test again.
- Restarting the server starts a new network. The old record is not reloaded.

## Hosting It Online

The `Dockerfile` is set up as a shared public demo: `VIVA_PUBLIC_DEMO=true` lets every visitor use the controls, with a limit on runs per hour and a **Start fresh** button to reset the network. On your own computer the controls stay locked to your key. To lock a hosted copy, remove that line and set `VIVA_DASHBOARD_KEY`. All settings are listed at the top of `viva/server.py`.



## Live Video Demonstration
Youtube - https://youtu.be/FVkvBdSV16I
---

*The dashboard uses the Figtree font under the SIL Open Font License (see `viva/static/fonts`).*
