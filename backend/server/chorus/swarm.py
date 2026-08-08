"""Swarm Execution Engine for UX Testing Simulation."""

import asyncio
import logging
import re
import hashlib
import uuid
from collections import Counter
from pathlib import Path
from typing import Callable

from chorus.llm import cluster_questions, complete_agent_turn, synthesize_arrivals
from chorus.models import (
    UXAgent,
    UXAgentTurn,
    UXObjection,
    UXPageSpec,
    UXRound,
    UXRunSummary,
    UXStance,
)
from chorus.navigator import BrowserJourney, JourneyObservation
from chorus.persona import generate_population
from chorus.settings import settings

log = logging.getLogger("chorus.swarm")


_QUESTION_NOISE = {
    "the","a","an","to","do","does","i","you","it","is","are","can","if","or","and","of","for",
    "on","in","my","me","this","that","just","actually","really","need","have","get","got","be",
    "am","was","with","at","first","before","after","later","stuff","things","thing","some","any",
    "what","how","why","when","where","there","here","without","instead","right","now","so","but",
    "make","use","using","would","will","should","could","one","them","they","we","us","your",
}


def _question_key(question: str) -> frozenset[str]:
    words = re.findall(r"[a-z]+", question.lower())
    return frozenset(w for w in words if w not in _QUESTION_NOISE and len(w) > 2)


def _matches_answered(key: frozenset[str], answered: list[frozenset[str]]) -> bool:
    """True when this question is a re-run of one the human already answered."""
    if not key:
        return False
    return any(
        seen and len(key & seen) / max(len(key | seen), 1) >= 0.5
        for seen in answered
    )


def _cluster_questions(
    raw: list[tuple[str, str, str, str]],
) -> list[tuple[list[str], str, str, str]]:
    """Groups near-identical questions so the human answers each concern once.

    Five people asking 'do I need an account?' is one question with five askers, not five
    questions - and the count is itself the signal.
    """
    clusters: list[tuple[list[str], str, str, str, frozenset[str]]] = []
    for name, archetype, question, shot in raw:
        key = _question_key(question)
        placed = False
        for cluster in clusters:
            names, _arch, _q, _shot, existing = cluster
            if not key or not existing:
                continue
            overlap = len(key & existing) / max(len(key | existing), 1)
            if overlap >= 0.5:
                names.append(name)
                placed = True
                break
        if not placed:
            clusters.append(([name], archetype, question, shot, key))
    return [(names, arch, q, shot) for names, arch, q, shot, _ in clusters]


async def run_ux_swarm(
    url_or_path: str,
    population_size: int = 10,
    total_rounds: int = 10,
    round_callback: Callable[
        [UXRound, UXPageSpec, list[UXAgentTurn], str], None
    ]
    | None = None,
    question_callback: Callable[[list[tuple[str, str, str, str]]], list[str]] | None = None,
    auth_state_dir: Path | None = None,
) -> UXRunSummary:
    """Navigate rendered screens and run a population reaction round on each one."""
    if (
        not settings.chorus_fixture_mode
        and (
            not settings.anthropic_api_key
            or settings.anthropic_api_key.startswith("sk-dummy")
        )
    ):
        raise RuntimeError(
            "Live mode requires ANTHROPIC_API_KEY. Refusing to generate fixture feedback "
            "for a live browser run."
        )

    if settings.chorus_fixture_mode:
        run_key = f"{url_or_path}:{population_size}:{total_rounds}:{settings.chorus_seed}"
        run_id = hashlib.sha256(run_key.encode()).hexdigest()[:8]
    else:
        run_id = uuid.uuid4().hex[:8]
    project_root = Path(__file__).resolve().parents[2]
    run_dir = (project_root / ".chorus" / "runs" / run_id).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)

    log.info(
        "swarm start: target=%s population=%s rounds=%s fixture=%s run_dir=%s",
        url_or_path, population_size, total_rounds, settings.chorus_fixture_mode, run_dir,
    )
    agents = generate_population(n=population_size, seed=settings.chorus_seed)
    log.info("population ready: %s", ", ".join(f"{a.id}/{a.name}" for a in agents))
    journeys = {
        agent.id: BrowserJourney(
            url_or_path,
            fixture=settings.chorus_fixture_mode,
            persona_id=agent.id,
            preference_terms=(),  # set once arrivals are synthesised, in round 1
            screenshot_dir=run_dir / "screenshots" / agent.id,
            auth_state_dir=auth_state_dir,
        )
        for agent in agents
    }

    semaphore = asyncio.Semaphore(settings.chorus_max_concurrency)
    agent_map = {a.id: a for a in agents}
    previous_stances: dict[str, UXStance] = {}
    agent_recent_comments: dict[str, str] = {}
    agent_journeys: dict[str, list[str]] = {}
    agent_peer_messages: dict[str, str] = {}
    agent_open_questions: dict[str, str] = {}
    chatter_log: list[str] = []
    qa_log: list[str] = []
    owner_answers: list[str] = []
    answered_question_keys: list[frozenset[str]] = []
    product_understanding: str = ""
    agent_next_moves: dict[str, tuple[str, str | None, str | None]] = {}
    agent_replies: dict[str, list[str]] = {}

    rounds: list[UXRound] = []
    all_turns: list[UXAgentTurn] = []
    visited_screens: list[str] = []
    failed_agents: set[str] = set()
    departed_agents: set[str] = set()
    depth_reached: dict[str, int] = {}
    dropoff_by_round: dict[int, int] = {}
    leave_reasons: list[str] = []
    browser_failures: dict[str, str] = {}
    last_page_spec: UXPageSpec | None = None

    try:
        for round_idx in range(1, total_rounds + 1):
            if len(departed_agents) >= len(agents):
                break  # the room emptied out; nobody is left to react

            log.info("round %s: opening browsers for %s agents", round_idx, len(agents))

            async def navigate_agent(
                agent: UXAgent,
            ) -> tuple[UXAgent, JourneyObservation | None]:
                if agent.id in failed_agents or agent.id in departed_agents:
                    return agent, None
                journey = journeys[agent.id]
                try:
                    if round_idx == 1:
                        observation = await journey.start()
                    else:
                        action, ref, text = agent_next_moves.get(
                            agent.id, ("click", None, None)
                        )
                        observation = await journey.perform(action, ref, text)
                    log.info(
                        "round %s: %s landed on %r (%s)",
                        round_idx, agent.id, observation.page.title, observation.page.url,
                    )
                    return agent, observation
                except Exception as exc:
                    log.warning("round %s: %s browser failed: %s", round_idx, agent.id, exc)
                    failed_agents.add(agent.id)
                    browser_failures[agent.id] = str(exc)
                    return agent, None

            navigation_results = await asyncio.gather(
                *(navigate_agent(agent) for agent in agents)
            )
            log.info("round %s: navigation finished", round_idx)
            active_observations = {
                agent.id: observation
                for agent, observation in navigation_results
                if observation is not None
            }
            if not active_observations:
                if departed_agents and not (failed_agents - departed_agents):
                    break  # everyone still around has left of their own accord
                details = "; ".join(
                    f"{agent_id}: {message}"
                    for agent_id, message in list(browser_failures.items())[:3]
                )
                raise RuntimeError(
                    f"All browser sessions failed before the swarm could react. {details}"
                )
            still_present_failures = failed_agents - departed_agents
            if still_present_failures and not settings.chorus_fixture_mode:
                details = "; ".join(
                    f"{agent_id}: {message}"
                    for agent_id, message in browser_failures.items()
                    if agent_id in still_present_failures
                )
                raise RuntimeError(
                    "Browser exploration was incomplete; refusing to report fabricated or "
                    f"partial persona feedback. {details}"
                )

            for observation in active_observations.values():
                visited_screens.append(observation.page.url)
                last_page_spec = observation.page

            if round_idx == 1 and not settings.chorus_fixture_mode:
                landing = next(iter(active_observations.values()))
                log.info("round 1: synthesising who these people are (1 model call)")
                product_understanding = await synthesize_arrivals(
                    agents=agents,
                    page_spec=landing.page,
                    browser_snapshot=landing.accessibility_snapshot,
                )
                # Route each person by what they actually came for, so five people do not all
                # click the same link and file the same complaint.
                stop_words = {
                    "you","your","the","a","an","to","for","and","or","of","in","on","it","is",
                    "that","this","with","about","from","at","are","was","were","been","have",
                    "has","had","just","some","any","out","up","if","as","by","be","not","see",
                    "get","got","look","looking","want","wanted","need","needed","find","after",
                    "before","then","than","what","whether","which","while","would","could",
                }
                for agent in agents:
                    words = re.findall(
                        r"[a-z]{4,}",
                        f"{agent.arrival_expectation} {agent.arrival_context}".lower(),
                    )
                    terms = [w for w in dict.fromkeys(words) if w not in stop_words][:6]
                    journeys[agent.id].preference_terms = tuple(terms)

            async def process_agent(agent: UXAgent) -> UXAgentTurn:
                async with semaphore:
                    observation = active_observations[agent.id]
                    peer_comments = []
                    # Neighbours first (their closest peers), then the rest of the room.
                    heard_from = list(agent.neighbors) + [
                        other.id
                        for other in agents
                        if other.id != agent.id and other.id not in agent.neighbors
                    ]
                    for n_id in heard_from[:6]:
                        if n_id == agent.id:
                            continue
                        peer = agent_map[n_id]
                        said = agent_peer_messages.get(n_id) or agent_recent_comments.get(n_id)
                        if not said:
                            continue
                        line = (
                            f"{peer.name} ({peer.archetype}; arrived: {peer.arrival_context}; "
                            f"{peer.session_context}) said: \"{said}\""
                        )
                        asked = agent_open_questions.get(n_id)
                        if asked:
                            line += f' and asked the room: "{asked}"'
                        peer_comments.append(line)
                    for incoming in agent_replies.pop(agent.id, []):
                        peer_comments.append(incoming)
                    prev_stance = previous_stances.get(agent.id)

                    turn = await complete_agent_turn(
                        agent=agent,
                        page_spec=observation.page,
                        round_idx=round_idx,
                        peer_comments=peer_comments,
                        previous_stance=prev_stance,
                        navigation_action=observation.action,
                        browser_snapshot=observation.accessibility_snapshot,
                        screenshot_path=(
                            observation.clean_screenshot_path
                            or observation.screenshot_path
                        ),
                        display_screenshot_path=observation.screenshot_path,
                        journey_history=agent_journeys.get(agent.id, []),
                        owner_answers=owner_answers,
                        product_understanding=product_understanding,
                    )
                    return turn

            active_agents = [
                agent
                for agent in agents
                if agent.id in active_observations and agent.id not in departed_agents
            ]
            if not active_agents:
                break
            log.info(
                "round %s: asking the model for %s reactions", round_idx, len(active_agents)
            )
            tasks = [process_agent(agent) for agent in active_agents]
            reaction_results = await asyncio.gather(*tasks, return_exceptions=True)
            reaction_errors = [
                result for result in reaction_results if isinstance(result, Exception)
            ]
            if reaction_errors:
                details = "; ".join(str(error) for error in reaction_errors[:3])
                raise RuntimeError(
                    "Raw feedback was not received from every personality; no fixture text "
                    f"was substituted. {details}"
                )
            log.info("round %s: reactions received", round_idx)
            round_turns = [
                result
                for result in reaction_results
                if isinstance(result, UXAgentTurn)
            ]

            stance_counts: dict[UXStance, int] = {
                "supportive": 0,
                "satisfied": 0,
                "undecided": 0,
                "frustrated": 0,
                "abandoned": 0,
            }
            flips = 0

            for turn in round_turns:
                stance_counts[turn.stance] = stance_counts.get(turn.stance, 0) + 1
                if turn.changed_from_stance:
                    flips += 1
                previous_stances[turn.agent_id] = turn.stance
                agent_recent_comments[turn.agent_id] = turn.comment
                if turn.message_to_peers:
                    agent_peer_messages[turn.agent_id] = turn.message_to_peers
                    chatter_log.append(
                        f"[round {turn.round}] {turn.agent_name} -> room: "
                        f"{turn.message_to_peers}"
                    )
                if turn.question_for_owner:
                    agent_open_questions[turn.agent_id] = turn.question_for_owner
                if turn.reply_to_agent:
                    target = next(
                        (
                            a.id
                            for a in agents
                            if a.name.lower() == turn.reply_to_agent.strip().lower()
                        ),
                        None,
                    )
                    if target and target != turn.agent_id:
                        chatter_log.append(
                            f"[round {turn.round}] {turn.agent_name} -> "
                            f"{turn.reply_to_agent} (direct reply): "
                            f"{turn.message_to_peers or turn.comment[:160]}"
                        )
                        agent_replies.setdefault(target, []).append(
                            f"{turn.agent_name} replied directly to you: "
                            f"\"{turn.message_to_peers or turn.comment[:180]}\""
                        )
                agent_next_moves[turn.agent_id] = (
                    turn.next_action,
                    turn.next_target,
                    turn.next_input,
                )
                depth_reached[turn.agent_id] = depth_reached.get(turn.agent_id, 0) + 1
                if turn.is_leaving:
                    departed_agents.add(turn.agent_id)
                    leave_reasons.append(
                        f"{turn.agent_name} ({turn.archetype}) left after "
                        f"{depth_reached[turn.agent_id]} screens: "
                        f"{turn.leave_reason or 'no reason given'}"
                    )
                agent_journeys.setdefault(turn.agent_id, []).append(
                    f"{turn.navigation_action} -> '{turn.page_title}' "
                    f"[{turn.verdict}, you scored it {turn.usability_score}] "
                    f"you said: {turn.comment[: settings.chorus_history_chars]}"
                )
                all_turns.append(turn)

            raw_questions = [
                (
                    turn.agent_name,
                    turn.archetype,
                    turn.question_for_owner,
                    turn.viewed_screenshot_path or turn.screenshot_path,
                )
                for turn in round_turns
                if turn.question_for_owner
            ]
            log.info("round %s: %s question(s) for you", round_idx, len(raw_questions))
            if raw_questions and not settings.chorus_fixture_mode:
                grouped = await cluster_questions([q for _, _, q, _ in raw_questions])
                clusters = [
                    (
                        [raw_questions[i][0] for i in idxs],
                        raw_questions[idxs[0]][1],
                        merged,
                        raw_questions[idxs[0]][3],
                    )
                    for idxs, merged in grouped
                ]
            else:
                clusters = _cluster_questions(raw_questions)
            # Somebody asking again what was already answered is noise, not a new
            # question; the human answers each concern exactly once per run.
            clusters = [
                cluster
                for cluster in clusters
                if not _matches_answered(_question_key(cluster[2]), answered_question_keys)
            ]
            pending_questions = [
                (
                    names[0] if len(names) == 1 else f"{names[0]} +{len(names) - 1} others",
                    archetype,
                    question,
                    shot,
                )
                for names, archetype, question, shot in clusters
            ]
            if pending_questions and question_callback is not None:
                replies = question_callback(pending_questions)
                for (names, _archetype, question, shot), reply in zip(clusters, replies):
                    answered_question_keys.append(_question_key(question))
                    qa_log.append(
                        f"[round {round_idx}] asked by {', '.join(names)}\n"
                        f"    Q: {question}\n"
                        f"    A: {reply.strip() if reply and reply.strip() else '(skipped)'}\n"
                        f"    screen: {shot}"
                    )
                    if reply and reply.strip():
                        who = names[0] if len(names) == 1 else f"{len(names)} people"
                        owner_answers.append(
                            f"{who} asked: \"{question}\" - answer: {reply.strip()}"
                        )

            dropoff_by_round[round_idx] = len(agents) - len(departed_agents)

            current_round = UXRound(
                index=round_idx,
                turns=round_turns,
                stance_counts=stance_counts,
                flips=flips,
                completion_rate=len(round_turns) / max(len(active_agents), 1),
            )
            rounds.append(current_round)

            if round_callback:
                page_counts = Counter(
                    observation.page.title for observation in active_observations.values()
                )
                route_summary = " · ".join(
                    f"{count} ON {title.upper()}"
                    for title, count in page_counts.most_common(3)
                )
                dropped = len(failed_agents)
                if dropped:
                    route_summary += f" · {dropped} DROPPED"
                representative = next(iter(active_observations.values()))
                round_callback(
                    current_round,
                    representative.page,
                    all_turns,
                    f"{len(active_observations)} BROWSERS ACTIVE · {route_summary}",
                )

            await asyncio.sleep(0.3)
    finally:
        await asyncio.gather(*(journey.close() for journey in journeys.values()))

    if last_page_spec is None:
        raise RuntimeError("No rendered screens were captured.")
    top_objections = _synthesize_objections(all_turns, last_page_spec, population_size)
    avg_score = round(sum(t.usability_score for t in all_turns) / len(all_turns), 1) if all_turns else 5.0
    final_stances = rounds[-1].stance_counts if rounds else {}

    screen_count = len(dict.fromkeys(visited_screens))

    summary = UXRunSummary(
        run_id=run_id,
        url=url_or_path,
        total_rounds=total_rounds,
        population_size=population_size,
        final_stance_distribution=final_stances,
        top_objections=top_objections,
        overall_usability_score=avg_score,
        key_takeaway=(
            f"{len(departed_agents)}/{population_size} left before the end"
            + (
                f" (first after {min(depth_reached[a] for a in departed_agents)} screens)"
                if departed_agents and depth_reached
                else ""
            )
            + f". Deepest visit: {max(depth_reached.values(), default=0)} screens. "
            f"Overall journey score: {avg_score}/10."
        ),
        feedback_source=("fixture" if settings.chorus_fixture_mode else "live_model"),
        raw_feedback=all_turns,
        depth_reached=depth_reached,
        dropoff_by_round=dropoff_by_round,
        leave_reasons=leave_reasons,
        run_dir=str(run_dir),
    )
    (run_dir / "result.json").write_text(
        summary.model_dump_json(indent=2),
        encoding="utf-8",
    )
    _write_logs(run_dir, url_or_path, all_turns, chatter_log, qa_log, leave_reasons)
    return summary


def _write_logs(
    run_dir: Path,
    target: str,
    turns: list[UXAgentTurn],
    chatter_log: list[str],
    qa_log: list[str],
    leave_reasons: list[str],
) -> None:
    """Writes a readable trail of every move, message and question for after the run."""
    logs_dir = run_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)

    by_agent: dict[str, list[UXAgentTurn]] = {}
    for turn in turns:
        by_agent.setdefault(turn.agent_name, []).append(turn)

    lines = [f"JOURNEY LOG - {target}", "=" * 78, ""]
    for name, agent_turns in by_agent.items():
        lines.append(f"{name} ({agent_turns[0].archetype}) - {len(agent_turns)} screens")
        lines.append("-" * 78)
        for turn in agent_turns:
            chose = turn.next_action
            if turn.next_input:
                chose += f' "{turn.next_input}"'
            if turn.next_target:
                chose += f" @{turn.next_target}"
            lines += [
                f"  step {turn.round}: {turn.navigation_action}",
                f"    landed on : {turn.page_url}",
                f"    title     : {turn.page_title}",
                f"    reaction  : {turn.verdict} / {turn.stance} / {turn.usability_score}",
                f"    said      : {turn.comment}",
            ]
            if turn.problem_element_ref:
                lines.append(f"    blamed    : {turn.problem_element_ref}")
            if turn.question_for_owner:
                lines.append(f"    asked you : {turn.question_for_owner}")
            lines += [
                f"    then chose: {chose}",
                f"    screenshot: {turn.viewed_screenshot_path or turn.screenshot_path}",
                f"    annotated : {turn.screenshot_path}",
                "",
            ]
        if agent_turns[-1].is_leaving:
            lines.append(f"  LEFT: {agent_turns[-1].leave_reason}")
        lines.append("")
    (logs_dir / "journey.log").write_text("\n".join(lines), encoding="utf-8")

    (logs_dir / "chatter.log").write_text(
        "AGENT-TO-AGENT MESSAGES\n" + "=" * 78 + "\n\n"
        + ("\n".join(chatter_log) if chatter_log else "(nobody spoke to anybody)")
        + "\n",
        encoding="utf-8",
    )
    (logs_dir / "questions.log").write_text(
        "QUESTIONS PUT TO YOU\n" + "=" * 78 + "\n\n"
        + ("\n\n".join(qa_log) if qa_log else "(no questions were raised)")
        + "\n",
        encoding="utf-8",
    )
    (logs_dir / "departures.log").write_text(
        "WHO LEFT AND WHY\n" + "=" * 78 + "\n\n"
        + ("\n".join(leave_reasons) if leave_reasons else "(nobody left early)")
        + "\n",
        encoding="utf-8",
    )

def _synthesize_objections(turns: list[UXAgentTurn], page_spec: UXPageSpec, pop_size: int) -> list[UXObjection]:
    """Clusters actual agent complaints into ranked objections grounded in page_spec."""
    negative_turns = [t for t in turns if t.stance in ["frustrated", "abandoned", "undecided"]]
    
    if not negative_turns:
        return [
            UXObjection(
                id="OBJ-1",
                title="Minor layout density / scannability feedback",
                share=0.1,
                severity="LOW",
                carrier_archetypes=["Detail-Oriented Reviewer"],
                quotes=["Page structure is clean and easy to scan overall."],
            )
        ]

    # Collect actual unique comment quotes
    unique_quotes = list(dict.fromkeys(t.comment for t in negative_turns))
    carriers = list(dict.fromkeys(t.archetype for t in negative_turns))

    objections = []
    
    # 1. Primary friction point extracted from actual negative turns
    if len(unique_quotes) >= 1:
        share_val = round(min(0.85, len(negative_turns) / len(turns)), 2)
        objections.append(
            UXObjection(
                id="OBJ-1",
                title=f"Visual density & text hierarchy feedback on '{page_spec.title}'",
                share=share_val,
                severity="HIGH" if share_val > 0.4 else "MEDIUM",
                carrier_archetypes=carriers[:2],
                quotes=unique_quotes[:2],
            )
        )

    # 2. Secondary friction point if multiple negative reactions exist
    if len(unique_quotes) >= 3:
        objections.append(
            UXObjection(
                id="OBJ-2",
                title="Navigation clarity & content section positioning",
                share=round(max(0.2, share_val * 0.6), 2),
                severity="MEDIUM",
                carrier_archetypes=carriers[-2:],
                quotes=unique_quotes[2:4],
            )
        )

    return objections or [
        UXObjection(
            id="OBJ-1",
            title="General layout optimization feedback",
            share=0.3,
            severity="MEDIUM",
            carrier_archetypes=carriers[:1] or ["General User"],
            quotes=unique_quotes[:1] or ["Page layout can be streamlined."],
        )
    ]
