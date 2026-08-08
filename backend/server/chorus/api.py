"""FastAPI bridge between the CHORUS swarm and the 3D audience frontend.

One run = one auditorium. Every agent in the swarm is a seat in the room. When an
agent has a question for the product owner the swarm blocks on `question_callback`;
that is exactly the moment the frontend raises a hand. The human answers through
the browser, the answer is handed back to the swarm, and the next hand goes up.

State is kept in memory on purpose: this is a single-operator demo server.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from chorus.models import UXAgentTurn, UXPageSpec, UXRound, UXRunSummary
from chorus.settings import settings
from chorus.swarm import run_ux_swarm

RUNS_ROOT = (Path(__file__).resolve().parents[2] / ".chorus" / "runs").resolve()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("chorus.api")


class StartRunRequest(BaseModel):
    url: str = "https://news.ycombinator.com"
    population: int = 10
    rounds: int = 6
    fixture: bool = False


class AnswerRequest(BaseModel):
    question_id: str
    answer: str = ""


class PendingQuestion(BaseModel):
    id: str
    asker: str  # display label from the swarm, e.g. "Sunita +2 others"
    name: str  # single name used to seat them in the room
    archetype: str
    question: str
    seat: int = 0  # which chair in the room raises its hand
    screenshot: str | None = None
    answer: str | None = None


class RunState:
    """Everything the frontend polls for, guarded by one lock."""

    def __init__(self, run_id: str, request: StartRunRequest) -> None:
        self.run_id = run_id
        self.request = request
        self.lock = threading.Lock()
        self.status = "starting"  # starting | running | waiting | done | error
        self.error: str | None = None
        self.round = 0
        self.roster: list[dict[str, str]] = []  # seat order, first-seen first
        self._seats: dict[str, int] = {}
        self.events: list[dict[str, Any]] = []  # live feed of what the room is doing
        self._logged_turns: set[tuple[str, int]] = set()
        self.pending: list[PendingQuestion] = []
        self.answered_event = threading.Event()
        self.turns: list[UXAgentTurn] = []
        self.summary: UXRunSummary | None = None
        self.page_title = ""
        self.action = ""

    def seat_of(self, name: str) -> int:
        if name not in self._seats:
            self._seats[name] = len(self._seats)
        return self._seats[name]

    def note_turns(self, turns: list[UXAgentTurn]) -> None:
        self.turns = turns
        seen = {entry["name"] for entry in self.roster}
        for turn in turns:
            if turn.agent_name not in seen:
                seen.add(turn.agent_name)
                self.roster.append(
                    {
                        "id": turn.agent_id,
                        "name": turn.agent_name,
                        "archetype": turn.archetype,
                        "seat": str(self.seat_of(turn.agent_name)),
                    }
                )
            self._log_turn(turn)

    def _log_turn(self, turn: UXAgentTurn) -> None:
        """Turns one agent's step into feed lines, exactly once."""
        key = (turn.agent_id, turn.round)
        if key in self._logged_turns:
            return
        self._logged_turns.add(key)

        seat = self.seat_of(turn.agent_name)

        def emit(kind: str, text: str) -> None:
            self.events.append(
                {
                    "id": f"{turn.agent_id}-{turn.round}-{kind}",
                    "round": turn.round,
                    "name": turn.agent_name,
                    "seat": seat,
                    "kind": kind,
                    "text": text,
                }
            )

        if turn.navigation_action:
            emit("moved", f"{turn.navigation_action} → {turn.page_title or turn.page_url}")
        emit(turn.verdict, turn.comment)
        if turn.message_to_peers:
            target = turn.reply_to_agent or "the room"
            emit("said", f"to {target}: {turn.message_to_peers}")
        if turn.question_for_owner:
            emit("asked", turn.question_for_owner)
        if turn.is_leaving:
            emit("left", turn.leave_reason or "closed the tab")


RUNS: dict[str, RunState] = {}

app = FastAPI(title="CHORUS Audience API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _relative_shot(path: str | None) -> str | None:
    """Turns an absolute screenshot path into something the browser can request."""
    if not path:
        return None
    try:
        return str(Path(path).resolve().relative_to(RUNS_ROOT))
    except (ValueError, OSError):
        return None


def _run_swarm(state: RunState) -> None:
    started_at = time.monotonic()

    def elapsed() -> str:
        return f"[{time.monotonic() - started_at:6.1f}s]"

    def on_round(
        round_data: UXRound,
        page_spec: UXPageSpec,
        all_turns: list[UXAgentTurn],
        action: str,
    ) -> None:
        log.info(
            "%s ROUND %s DONE  %s turns  page=%r  %s",
            elapsed(), round_data.index, len(round_data.turns), page_spec.title, action,
        )
        for turn in round_data.turns:
            log.info(
                "%s   %s (%s) %s score=%s :: %s",
                elapsed(), turn.agent_name, turn.stance, turn.verdict,
                turn.usability_score, turn.comment[:110],
            )
            if turn.question_for_owner:
                log.info("%s   %s ASKS YOU: %s", elapsed(), turn.agent_name, turn.question_for_owner)
        with state.lock:
            state.round = round_data.index
            state.page_title = page_spec.title
            state.action = action
            state.note_turns(list(all_turns))

    def ask_owner(questions: list[tuple[str, str, str, str]]) -> list[str]:
        """Blocks the swarm while the human works through the raised hands."""
        pending = [
            PendingQuestion(
                id=f"q{state.round}-{index}",
                asker=asker,
                name=asker.split(" +")[0].strip(),
                archetype=archetype,
                question=question,
                screenshot=_relative_shot(shot),
            )
            for index, (asker, archetype, question, shot) in enumerate(questions)
        ]
        log.info("%s %s QUESTION(S) RAISED - waiting on you", elapsed(), len(pending))
        for item in pending:
            log.info("%s   seat %s %s: %s", elapsed(), item.seat, item.name, item.question)
        with state.lock:
            for item in pending:
                item.seat = state.seat_of(item.name)
            state.pending = pending
            state.status = "waiting"
            state.answered_event.clear()

        state.answered_event.wait()
        log.info("%s answers received, swarm resuming", elapsed())

        with state.lock:
            answers = [item.answer or "" for item in state.pending]
            state.pending = []
            state.status = "running"
        return answers

    async def main() -> UXRunSummary:
        return await run_ux_swarm(
            state.request.url,
            population_size=state.request.population,
            total_rounds=state.request.rounds,
            round_callback=on_round,
            question_callback=ask_owner,
        )

    try:
        settings.chorus_fixture_mode = bool(state.request.fixture)
        log.info(
            "%s RUN %s START  url=%s  population=%s  rounds=%s  fixture=%s  api_key=%s",
            elapsed(), state.run_id, state.request.url, state.request.population,
            state.request.rounds, settings.chorus_fixture_mode,
            "set" if settings.anthropic_api_key else "MISSING",
        )
        with state.lock:
            state.status = "running"
        summary = asyncio.run(main())
        log.info("%s RUN %s COMPLETE  score=%s", elapsed(), state.run_id, summary.overall_usability_score)
        with state.lock:
            state.summary = summary
            state.note_turns(list(summary.raw_feedback))
            state.status = "done"
    except Exception as exc:  # the frontend needs the reason, not a silent stall
        log.error("%s RUN %s FAILED: %s", elapsed(), state.run_id, exc)
        log.error(traceback.format_exc())
        with state.lock:
            state.error = str(exc)
            state.status = "error"
            state.pending = []
        state.answered_event.set()


@app.post("/api/runs")
def start_run(request: StartRunRequest) -> dict[str, str]:
    run_id = uuid.uuid4().hex[:8]
    state = RunState(run_id, request)
    RUNS[run_id] = state
    log.info("POST /api/runs -> %s (%s)", run_id, request.url)
    threading.Thread(target=_run_swarm, args=(state,), daemon=True).start()
    return {"run_id": run_id}


def _get(run_id: str) -> RunState:
    state = RUNS.get(run_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Unknown run")
    return state


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict[str, Any]:
    state = _get(run_id)
    with state.lock:
        return {
            "run_id": run_id,
            "status": state.status,
            "error": state.error,
            "url": state.request.url,
            "round": state.round,
            "total_rounds": state.request.rounds,
            "page_title": state.page_title,
            "action": state.action,
            "roster": state.roster,
            "pending": [item.model_dump() for item in state.pending],
            "log": state.events[-60:],
            "report": _report(state) if state.status == "done" else None,
        }


@app.post("/api/runs/{run_id}/answer")
def answer(run_id: str, request: AnswerRequest) -> dict[str, str]:
    """Records one answer. The swarm resumes once every raised hand is handled."""
    state = _get(run_id)
    with state.lock:
        target = next((item for item in state.pending if item.id == request.question_id), None)
        if target is None:
            raise HTTPException(status_code=404, detail="Unknown question")
        target.answer = request.answer
        all_answered = all(item.answer is not None for item in state.pending)
    if all_answered:
        state.answered_event.set()
    return {"status": "ok"}


@app.get("/api/runs/{run_id}/report")
def report(run_id: str) -> dict[str, Any]:
    state = _get(run_id)
    with state.lock:
        return _report(state)


def _report(state: RunState) -> dict[str, Any]:
    """Per-person concerns, so the room can float a popup over each head."""
    people: dict[str, dict[str, Any]] = {}
    for turn in state.turns:
        person = people.setdefault(
            turn.agent_name,
            {
                "name": turn.agent_name,
                "archetype": turn.archetype,
                "seat": state.seat_of(turn.agent_name),
                "stance": turn.stance,
                "score": turn.usability_score,
                "concerns": [],
            },
        )
        person["stance"] = turn.stance
        person["score"] = turn.usability_score
        if turn.verdict == "problem":
            person["concerns"].append(
                {
                    "round": turn.round,
                    "text": turn.comment,
                    "element": turn.problem_element_ref,
                    "page": turn.page_title or turn.page_url,
                    "screenshot": _relative_shot(
                        turn.viewed_screenshot_path or turn.screenshot_path
                    ),
                }
            )

    for person in people.values():
        person["main_concern"] = (
            person["concerns"][0]["text"] if person["concerns"] else "No blocking problem"
        )

    summary = state.summary
    return {
        "people": sorted(people.values(), key=lambda p: p["seat"]),
        "score": summary.overall_usability_score if summary else None,
        "takeaway": summary.key_takeaway if summary else "",
        "objections": [o.model_dump() for o in summary.top_objections] if summary else [],
    }


@app.get("/api/shots/{path:path}")
def shot(path: str) -> FileResponse:
    """Serves a screenshot from inside the runs directory, and nowhere else."""
    target = (RUNS_ROOT / path).resolve()
    if not target.is_file() or RUNS_ROOT not in target.parents:
        raise HTTPException(status_code=404, detail="No such screenshot")
    return FileResponse(target)


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {"ok": True, "fixture_mode": settings.chorus_fixture_mode}
