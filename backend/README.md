# CHORUS

Simulate how a real population reacts to anything — before you ship it.

```
$ chorus test https://news.ycombinator.com

┌ BACKTEST ─ SOFTWARE & WEBSITE UX TESTING ─ AUG 2026 ──────────────────────────┐
│   TARGET URL                             https://news.ycombinator.com          │
│   POPULATION                             10 Synthetic Agents                   │
│   MODEL                                  gpt-5.6-luna (Batch Processing)      │
│   STATUS                                 Live Swarm Simulation Active          │
└────────────────────────────────────────────────────────────────────────────────┘
```

## What this is

Software can query facts, compute, and generate text. It can't yet answer *"how will real people react to this interface before we ship it?"* — so every software launch, redesign, and feature is shipped into uncertainty and validated after the fact.

CHORUS UX Swarm turns any website or app URL into a simulated reaction from a calibrated synthetic population of 30-parameter human personas in under a minute. 

**Key Features:**
- **Concurrent Rendered Browser Journeys**: Gives every personality an isolated Chrome session, navigates all sessions concurrently, and re-observes each rendered DOM after every transition.
- **DOM to Visual Perception Engine**: Converts each rendered screen into a Spatial Viewport Layout Model (above/below fold, visual hierarchy, element prominence, clutter scores).
- **30-Parameter Persona Matrix**: Generates non-hardcoded, realistic human personas (tech literacy, patience, cynicism, privacy concern, visual noise tolerance, peer susceptibility).
- **Emergent Multi-Agent Swarm**: Agents navigate the site, debate peers in real-time, share complaints, and flip stances across 10 rounds.
- **WhatsApp-Style Tester Thread**: The final report prints every personality's screen-by-screen message as `GOOD`, `PROBLEM`, or `NO OPINION`, with a link to the annotated screenshot they were viewing. Feedback is not rewritten into suggested fixes.
- **Screenshot-Grounded Reactions**: Live agents receive the rendered screenshot plus its accessibility map, so a problem can reference the numbered element visible in the evidence image. Live failures never fall back to fixture prose.
- **Ratatui-Style Dark Mode TUI**: Real-time God's Eye View node constellation map, live murmur feed, stance distribution bars, and ranked UX friction points.

---

## Running CHORUS UX Swarm

Install the browser driver once for live navigation:

```bash
npm install -g agent-browser
agent-browser install
```

### 1. Interactive Launcher

Run directly from the root directory without complex flags:

```bash
./chorus
```

This launches an interactive setup screen prompting for your **Target Website URL**, **Population Size (Agents)**, and **Swarm Rounds**.

### 2. Direct Target Execution

Pass any website URL or local HTML file path directly:

```bash
./chorus https://ayushbohra.brnch.in
```

### 3. Custom Swarm Parameters

Specify population size (`-n`) and total rounds (`-r`):

```bash
./chorus -n 15 -r 10 https://news.ycombinator.com
```

`-n 10` launches ten isolated browser sessions. Route selection is weighted by
personality: price-sensitive agents prioritize pricing, privacy advocates look
for privacy/security, and detail-oriented agents prefer documentation and
feature detail. Browser actions and model reactions run concurrently.

The terminal ends with a chronological group-chat-style transcript. Every
message contains the tester's raw reaction, verdict, browser action, and a
clickable screenshot attachment. Evidence and the machine-readable transcript
are saved under `.chorus/runs/<run_id>/`.

### 4. Offline Fixture Mode (Zero API Key Needed)

To run fully offline and deterministically:

```bash
./chorus --fixture -n 10 -r 3 https://news.ycombinator.com
```

### 5. Using Makefile Shortcuts

```bash
# Run default target
make run

# Run quick smoke test
make smoke
```

---

## 3D Audience Frontend (FastAPI bridge)

The same swarm can run as a room of people instead of a terminal. Start the API:

```bash
cd server
uvicorn chorus.api:app --port 8000 --reload
```

Then run the frontend (`gaze-audience-react`) with `pnpm dev`. Point it elsewhere with
`VITE_CHORUS_API=http://host:port` if the API is not on `localhost:8000`.

Every agent in the population is a seat. When the swarm blocks on `question_callback`,
those seats raise their hands; calling on one walks them to the stage with the screenshot
they were stuck on displayed on their laptop. Your typed or transcribed answer is fed back
into the swarm as the owner's reply, and the next hand goes up. At the end each person
floats their main concern above their head, and clicking them opens every concern they
filed with the evidence screenshots.

| Endpoint | Purpose |
| --- | --- |
| `POST /api/runs` | Start a run (`url`, `population`, `rounds`, `fixture`) |
| `GET /api/runs/{id}` | Poll status, roster, raised hands, and the final report |
| `POST /api/runs/{id}/answer` | Answer one raised hand (`question_id`, `answer`) |
| `GET /api/shots/{path}` | Serve a screenshot from that run |

---

## Configuration (`.env`)

Add your OpenAI API key to `.env` in the root directory:

```env
OPENAI_API_KEY=sk-proj-...
CHORUS_OPENAI_MODEL=gpt-5.6-luna
CHORUS_MAX_CONCURRENCY=40
CHORUS_ROUND_TIMEOUT=90
```

Live mode sends each captured app screenshot and its accessibility snapshot to
the configured OpenAI model. Do not test pages containing secrets, personal
data, or authenticated customer information unless you are authorized to send
that data. Fixture mode makes no network calls and labels all feedback as
fixture-generated.

---

## Stack

- **Python 3.11+**
- **Typer**: CLI engine
- **Rich**: Terminal rendering & Ratatui-style live layout canvas
- **OpenAI SDK**: `gpt-5.6-luna` batch execution
- **Pydantic v2**: Strict data contracts & schemas
- **BeautifulSoup4 & HTTPX**: Web page parsing & DOM layout extraction
- **uv**: Package management

---

## Docs

| File | Description |
|---|---|
| [`AGENTS.md`](AGENTS.md) | Development rules & hackathon guidelines |
| [`docs/PRD.md`](docs/PRD.md) | Product Requirements Document |
| [`docs/CLI_SPEC.md`](docs/CLI_SPEC.md) | Exact CLI command surface |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Engine module map & data flow |
| [`docs/DATA_CONTRACTS.md`](docs/DATA_CONTRACTS.md) | Pydantic data schemas |

Built at Push to Prod, Bengaluru, August 2026.
