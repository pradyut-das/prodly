"""LLM Provider Client for Anthropic Claude and Page-Grounded Fixture Mode."""

import asyncio
import base64
import hashlib
import json
import logging
import re
import random
from pathlib import Path

from anthropic import AsyncAnthropic

from chorus.models import UXAgent, UXAgentTurn, UXPageSpec, UXStance
from chorus.settings import settings

log = logging.getLogger("chorus.llm")

_client: AsyncAnthropic | None = None


class AgentFeedbackError(RuntimeError):
    """Raised when genuine live persona feedback cannot be obtained."""


_TURN_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["good", "problem", "no_opinion"]},
        "stance": {
            "type": "string",
            "enum": ["supportive", "satisfied", "undecided", "frustrated", "abandoned"],
        },
        "usability_score": {"type": "number"},
        "message": {"type": "string"},
        "problem_element_ref": {"type": ["string", "null"]},
        "reply_to_agent": {"type": ["string", "null"]},
        "message_to_peers": {"type": ["string", "null"]},
        "question_for_owner": {"type": ["string", "null"]},
        "next_action": {
            "type": "string",
            "enum": ["click", "type_and_search", "go_back", "scroll_down"],
        },
        "next_target": {"type": ["string", "null"]},
        "next_input": {"type": ["string", "null"]},
        "leaving": {"type": "boolean"},
        "leave_reason": {"type": ["string", "null"]},
    },
    "required": [
        "verdict",
        "stance",
        "usability_score",
        "message",
        "problem_element_ref",
        "reply_to_agent",
        "message_to_peers",
        "question_for_owner",
        "next_action",
        "next_target",
        "next_input",
        "leaving",
        "leave_reason",
    ],
    "additionalProperties": False,
}


def get_anthropic_client() -> AsyncAnthropic:
    global _client
    if _client is None:
        api_key = settings.anthropic_api_key or "sk-dummy-key"
        _client = AsyncAnthropic(api_key=api_key)
    return _client


_ARRIVAL_SCHEMA = {
    "type": "object",
    "properties": {
        "product_understanding": {"type": "string"},
        "people": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "occupation": {"type": "string"},
                    "arrival_context": {"type": "string"},
                    "arrival_expectation": {"type": "string"},
                    "session_context": {"type": "string"},
                },
                "required": [
                    "occupation",
                    "arrival_context",
                    "arrival_expectation",
                    "session_context",
                ],
                "additionalProperties": False,
            },
        },
    },
    "required": ["product_understanding", "people"],
    "additionalProperties": False,
}


async def synthesize_arrivals(
    agents: list[UXAgent],
    page_spec: UXPageSpec,
    browser_snapshot: str = "",
    screenshot_path: str = "",
) -> str:
    """Derives who realistically shows up at THIS product and why, then assigns it to the agents.

    Nothing about the relationship is assumed up front: the landing screen decides whether this
    thing even has customers, trials, prices, or an audience that would ever pay for it.
    """
    client = get_anthropic_client()

    prompt = f"""Look at this landing screen and work out what this actually is.

URL: {page_spec.url}
Title: {page_spec.title}
What is on it: {page_spec.text_content_summary[:1200]}
Elements: {browser_snapshot[: settings.chorus_snapshot_chars]}

First, in "product_understanding", say plainly (a) what kind of thing this is, (b) what someone is
actually here to DO with it, and (c) what counts as getting what they came for. Do not assume it is
a paid software product with ads, trials, pricing pages, or salespeople, and do not assume people
browse and buy. It might be a forum to read, a tool to operate, a dashboard to check, a form to
submit, a document to find, a service to book, a game to play, a community to join, a shop to buy
from, or infrastructure other software talks to. Someone using a tool wants to complete a task;
someone reading wants to find something worth their time; someone evaluating wants proof. Say which
of those this is.

Then invent {len(agents)} different real people who are in the room where this was just presented.
They all sat through the same live demo of THIS thing on stage, and are now going through it
themselves on their own devices, immediately afterwards. Nobody found this through an ad, a search,
a link from a friend, a newsletter, or a group chat - they are here because they watched the
presentation. For each person give:
- occupation: their actual job, in plain words. Mostly ordinary people, not software professionals,
  unless this thing genuinely only makes sense to a technical audience - judge that from the screen.
- arrival_context: what they took away from that presentation and why they are opening it now,
  phrased to follow the words "you ...". Vary how much of the talk they actually absorbed: some
  watched closely and want to reproduce what was demoed, some lost the thread, some only caught the
  claims, some are unconvinced, some are evaluating it for a team, some barely paid attention. Only
  mention a trial, a price, or a sales conversation if this thing plausibly has one.
- arrival_expectation: what they are hoping to get out of trying it now, in their terms - usually
  measured against what the presentation led them to expect. May be vague or idle.
- session_context: their situation while trying it in or just outside that room - device, the time
  they have before the next thing, distractions, conference connection quality, where they were
  sitting. Vary these; not everyone is a stressed professional on a phone.

Make them genuinely different from each other in what they took from the talk and how much they
care. Some should barely be invested at all."""

    response = await client.messages.create(
        model=settings.chorus_anthropic_model,
        max_tokens=2000,
        messages=[{"role": "user", "content": prompt}],
        output_config={"format": {"type": "json_schema", "schema": _ARRIVAL_SCHEMA}},
    )
    if response.stop_reason == "max_tokens":
        raise AgentFeedbackError("Arrival synthesis hit max_tokens before the JSON closed.")

    parsed = json.loads(next(b.text for b in response.content if b.type == "text"))
    people = parsed["people"]
    if not people:
        raise AgentFeedbackError("Arrival synthesis returned no people.")

    for idx, agent in enumerate(agents):
        person = people[idx % len(people)]
        arrival = person["arrival_context"].strip()
        # the prompt asks for a phrase following "you ...", but models often include it
        if arrival.lower().startswith("you "):
            arrival = arrival[4:].strip()
        agent.archetype = person["occupation"]
        agent.arrival_context = arrival
        agent.arrival_expectation = person["arrival_expectation"]
        agent.session_context = person["session_context"]

    return parsed["product_understanding"]


_CLUSTER_SCHEMA = {
    "type": "object",
    "properties": {
        "groups": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "question_numbers": {"type": "array", "items": {"type": "integer"}},
                    "merged_question": {"type": "string"},
                },
                "required": ["question_numbers", "merged_question"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["groups"],
    "additionalProperties": False,
}


async def cluster_questions(questions: list[str]) -> list[tuple[list[int], str]]:
    """Groups questions that are really the same concern worded differently.

    'Do I need an account?' and 'Do I have to sign in first?' share no keywords but are one
    question. Returns (indices, merged wording) per group; falls back to one-per-question.
    """
    if len(questions) < 2:
        return [([i], q) for i, q in enumerate(questions)]

    numbered = "\n".join(f"{i}. {q}" for i, q in enumerate(questions))
    try:
        response = await get_anthropic_client().messages.create(
            model=settings.chorus_anthropic_model,
            max_tokens=1000,
            messages=[
                {
                    "role": "user",
                    "content": (
                        "These questions were asked by different people testing the same product. "
                        "Group the ones that are really asking the same thing, even when the "
                        "wording differs completely (for example 'do I need an account' and 'do I "
                        "have to sign in first' are the same concern). Keep genuinely different "
                        "concerns in separate groups. Every question number must appear exactly "
                        "once across all groups. For each group write 'merged_question' as the "
                        "single clearest way to ask it, in the same plain voice.\n\n" + numbered
                    ),
                }
            ],
            output_config={"format": {"type": "json_schema", "schema": _CLUSTER_SCHEMA}},
        )
        parsed = json.loads(next(b.text for b in response.content if b.type == "text"))
        groups: list[tuple[list[int], str]] = []
        claimed: set[int] = set()
        for group in parsed["groups"]:
            idxs = [i for i in group["question_numbers"] if 0 <= i < len(questions)]
            idxs = [i for i in idxs if i not in claimed]
            if not idxs:
                continue
            claimed.update(idxs)
            groups.append((idxs, group["merged_question"] or questions[idxs[0]]))
        for i in range(len(questions)):
            if i not in claimed:
                groups.append(([i], questions[i]))
        return groups
    except Exception:
        return [([i], q) for i, q in enumerate(questions)]


async def complete_agent_turn(
    agent: UXAgent,
    page_spec: UXPageSpec,
    round_idx: int,
    peer_comments: list[str],
    previous_stance: UXStance | None = None,
    navigation_action: str = "OPEN APPLICATION",
    browser_snapshot: str = "",
    screenshot_path: str = "",
    journey_history: list[str] | None = None,
    owner_answers: list[str] | None = None,
    product_understanding: str = "",
    display_screenshot_path: str = "",
) -> UXAgentTurn:
    """Executes one agent turn in a round, returning a structured UXAgentTurn strictly grounded in page spec."""
    if settings.chorus_fixture_mode:
        return _generate_fixture_turn(
            agent,
            page_spec,
            round_idx,
            peer_comments,
            previous_stance,
            navigation_action,
            screenshot_path,
        )

    if not settings.anthropic_api_key or settings.anthropic_api_key.startswith("sk-dummy"):
        raise AgentFeedbackError(
            "Live raw feedback requires a valid ANTHROPIC_API_KEY; fixture fallback is disabled."
        )

    client = get_anthropic_client()

    answers = owner_answers or []
    answers_block = (
        "\n".join(f"  - {a}" for a in answers)
        if answers
        else "  (you have not asked anything yet)"
    )
    history = journey_history or []
    journey_recap = (
        "\n".join(f"  {i}. {step}" for i, step in enumerate(history, 1))
        if history
        else "  (nothing yet - this is the first screen you have landed on)"
    )

    section_names = [s.name for s in page_spec.sections]
    elements_summary = [f"{e.id}: {e.text}" for s in page_spec.sections for e in s.elements[:4]]

    system_prompt = f"""You are {agent.name}, a {agent.archetype}. You are trying to use this product for
your own reasons. You are not a designer, a tester, or a tech person, and nobody asked you to review
anything - you are just someone with a job trying to get something done.

What this thing appears to be: {product_understanding or 'not established yet - work it out as you go'}
Judge it as that kind of thing. Do not expect it to behave like some other kind of product.

How you got here: you {agent.arrival_context}.
What you expect to find: {agent.arrival_expectation}.
Your situation right now: you are {agent.session_context}. This shapes how much patience you have,
how much you will read, and what counts as friction for you.

Traits: {agent.traits.to_summary()}.
Patience: {agent.traits.patience}, Cynicism: {agent.traits.cynicism}, Politeness: {agent.traits.politeness}, Tech Savviness: {agent.traits.tech_savviness}.

Target Page: '{page_spec.title}' ({page_spec.url})
Navigation Event: {navigation_action}
Visual Noise Score: {page_spec.visual_noise_score}
Available Sections: {', '.join(section_names)}
Elements Present: {', '.join(elements_summary[:6])}
What you can click on this screen (the screenshot itself has no labels on it - this list is only so
you can name a thing precisely if something bothers you):
{browser_snapshot[: settings.chorus_snapshot_chars]}

Your journey so far (screens you already went through on this visit):
{journey_recap}

Answers you got back when you asked about this product:
{answers_block}

You did not come here to look at pages. You arrived with the expectation above, and you are trying to
satisfy it. Decide what someone like you, arriving that way, would be trying to accomplish, then keep
pursuing that same goal for the whole visit.

This is not the first thing you have seen. Whatever you already felt on the way here comes with you -
if you were annoyed before, you are still annoyed unless something fixed it.

Instructions:
1. Say what you FEEL right now, using this. Not an analysis, not a report, not advice. Just your
   honest in-the-moment reaction: annoyed, lost, relieved, bored, suspicious, pleasantly surprised.
2. Two or three sentences, the way you would actually say it out loud. Half-thoughts and
   frustration are fine. If you are bored, sound bored. If you are done, say you are done.
3. The element list is internal scaffolding. Never say an element id (e30, e39) or an internal
   name from it ("NC Banner new CBF mWeb") out loud - no real person knows those words exist.
   Describe things the way a person would point at them: "the app download banner", "the search
   box", "the big orange button".
4. Talk like a normal person, not like someone who works in software. You have never heard the
   words: friction, conversion, funnel, onboarding, UX, CTA, dark pattern, value proposition,
   user journey, blocker, flow, drop-off, pain point, intuitive, seamless, clean layout, clunky.
   Say plain things instead: "I can't find it", "I don't get what this does", "this is taking
   forever", "it's asking for too much before it shows me anything", "I'd have to ask someone
   younger to work this out". Compare it to things from your own working life, not to other
   software.
5. Your feeling comes from the whole visit, not just this screen. If something annoyed you two
   screens ago and still is not sorted, you are still annoyed - that carries.
6. What you came here for is the thing you care about. If you are not getting it, that is what you
   feel, even if the screen in front of you looks fine.
7. Do not make things up to complain about, and do not be nice about something that did not help
   you. If nothing much registered either way, say that.
8. Verdict "problem" if something bothered, confused, or stopped you. "good" if this actually got
   you somewhere. "no_opinion" if you genuinely feel nothing much yet.
9. You are in a group chat with the other people below. React to them like you would in a group
   chat: set "message_to_peers" to what you would actually type to them (one or two sentences),
   and "reply_to_agent" to the exact name of the person you are answering, or null. They came here
   for different reasons on different devices, so if their experience does not match yours, say so.
   Do not just agree with someone because they sounded sure of themselves.
10. You have used phones, apps and websites for years. You already know how these things work,
   so never ask about ordinary conventions - assume the normal answer and carry on. You know
   without asking that you can browse before signing in and that accounts are usually asked for at
   checkout, that carts hold things until you pay, that back undoes a wrong turn, that the
   magnifying glass is search, that menus hide behind the three lines, that cookie banners get
   dismissed, that delivery details come later in checkout. A question about any of that makes you
   sound like you have never used the internet. Assume it works the normal way; if it does NOT,
   that is a complaint, not a question.
10a. The person who built this is sitting next to you, so ask the things only THEY can answer -
   facts about this specific product that are not on the screen and that you cannot work out by
   clicking around. Things like: whether it does the particular thing you came for, whether it
   suits your specific situation, what something here actually means, whether a claim is true, why
   it is doing something unexpected, what happens after you commit. Ask about the thing in front
   of you right now, not in general, and only when you genuinely want the answer to decide what to
   do next. Use null when the screen already told you or convention already answers it.
   Never ask something that already appears in the answers block above, and never ask again
   what you asked on an earlier screen - you were answered once and you remember it. If your
   question was already answered, either act on that answer or ask nothing.
11. Select stance from: ["supportive", "satisfied", "undecided", "frustrated", "abandoned"].
12. Decide what YOU do next - you are driving, nobody is steering you:
   - "type_and_search": you want to look something up, or you have to type something in to get
     anywhere. Set "next_target" to the e-number of the box and "next_input" to exactly what you
     would type. If there is a box and you already know what you are after, most people type
     rather than click around - do that.
   - "click": set "next_target" to the e-number of the thing you would click.
   - "go_back": you took a wrong turn and want to undo it. Use this instead of complaining about
     where you ended up - a real person hits back within seconds.
   - "scroll_down": you want to see what is further down this screen.
   Pick what you would really do, not what seems thorough.
13. Decide whether you would still be here, and default to STAYING. You came here wanting
   something, and people do not abandon a real intention over one bad screen - they try another
   way. Before you even consider leaving, you should have genuinely had a go: searched for what
   you wanted, gone back from a wrong turn, tried a different route. Set "leaving" to true only
   when one of these is really true, and put which in "leave_reason":
   - you finished what you came to do
   - you have tried several genuinely different routes and the thing you need is not there
   - something hard-blocked you (it demands money, an account, or details you will not give)
   - you have been at this long enough that a real person with your life would stop
   Being annoyed, confused, or unimpressed is NOT a reason to leave - it is a reason to complain
   and keep trying. If you are getting somewhere, stay and go deeper: open the thing, read it,
   use it properly. Once you leave you are gone for good.
14. Score 1.0-10.0 for how the whole visit has felt so far, not just this screen: 1-3 you are giving
   up or about to, 4-6 still going but it is wearing on you, 7-8 fine, no complaints, 9-10 you got
   what you came for. Whatever annoyed you earlier still counts. Use the whole range - pick the
   number that matches how you actually feel, not a safe middling one.
"""

    user_prompt = f"Round {round_idx}/10.\n"
    if peer_comments:
        user_prompt += "Peer agents in your network said:\n" + "\n".join(f"- {c}" for c in peer_comments[:3]) + "\n"
    user_prompt += "What were you trying to do on this screen, and did it work? Answer as yourself."

    screenshot = Path(screenshot_path)
    if not screenshot.is_file():
        raise AgentFeedbackError(f"Screenshot evidence is missing: {screenshot_path}")
    encoded_screenshot = base64.b64encode(screenshot.read_bytes()).decode("ascii")

    last_error: Exception | None = None
    log.info("%s round %s: calling model (%s)", agent.id, round_idx, settings.chorus_anthropic_model)
    for attempt in range(3):
        try:
            response = await client.messages.create(
                model=settings.chorus_anthropic_model,
                max_tokens=settings.chorus_max_output_tokens,
                system=system_prompt,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": "image/png",
                                    "data": encoded_screenshot,
                                },
                            },
                            {"type": "text", "text": user_prompt},
                        ],
                    }
                ],
                output_config={"format": {"type": "json_schema", "schema": _TURN_SCHEMA}},
            )

            if response.stop_reason == "max_tokens":
                raise ValueError(
                    "Response hit max_tokens before the JSON closed; raise "
                    "CHORUS_MAX_OUTPUT_TOKENS or shorten the requested message length."
                )
            content = next(b.text for b in response.content if b.type == "text")
            parsed = json.loads(content)
            log.info("%s round %s: model replied (attempt %s)", agent.id, round_idx, attempt + 1)

            verdict = parsed["verdict"]
            if verdict not in {"good", "problem", "no_opinion"}:
                raise ValueError(f"Invalid verdict: {verdict}")
            new_stance = parsed["stance"]
            if new_stance not in {
                "supportive",
                "satisfied",
                "undecided",
                "frustrated",
                "abandoned",
            }:
                raise ValueError(f"Invalid stance: {new_stance}")
            score = float(parsed["usability_score"])
            if not 1.0 <= score <= 10.0:
                raise ValueError(f"Invalid usability score: {score}")
            comment = str(parsed["message"]).strip()
            if not comment:
                raise ValueError("Model returned empty feedback")
            question_for_owner = parsed.get("question_for_owner") or None
            next_action = parsed.get("next_action") or "click"
            next_target = parsed.get("next_target") or None
            if next_target is not None:
                ref_match = re.match(r"^(e\d+)$", str(next_target).removeprefix("@").strip(), re.I)
                next_target = ref_match.group(1).lower() if ref_match else None
            next_input = parsed.get("next_input") or None
            is_leaving = bool(parsed.get("leaving"))
            leave_reason = parsed.get("leave_reason") or None
            reply_to_agent = parsed.get("reply_to_agent") or None
            message_to_peers = parsed.get("message_to_peers") or None
            problem_element_ref = parsed.get("problem_element_ref")
            if problem_element_ref is not None:
                candidate_ref = str(problem_element_ref).removeprefix("@").strip()
                # Models return "e30, e56-e61" or free prose here; only a single ref is usable.
                match = re.match(r"^(e\d+)$", candidate_ref, re.IGNORECASE)
                problem_element_ref = match.group(1).lower() if match else None
            if verdict != "problem":
                problem_element_ref = None

            return UXAgentTurn(
                agent_id=agent.id,
                agent_name=agent.name,
                archetype=agent.archetype,
                round=round_idx,
                stance=new_stance,
                usability_score=score,
                comment=comment,
                changed_from_stance=(
                    previous_stance
                    if previous_stance and previous_stance != new_stance
                    else None
                ),
                page_title=page_spec.title,
                page_url=page_spec.url,
                navigation_action=navigation_action,
                verdict=verdict,
                problem_element_ref=problem_element_ref,
                next_action=next_action,
                next_target=next_target,
                next_input=next_input,
                is_leaving=is_leaving,
                leave_reason=leave_reason,
                question_for_owner=question_for_owner,
                reply_to_agent=reply_to_agent,
                message_to_peers=message_to_peers,
                screenshot_path=display_screenshot_path or str(screenshot.resolve()),
                viewed_screenshot_path=str(screenshot.resolve()),
            )
        except Exception as exc:
            log.warning(
                "%s round %s: model attempt %s failed: %s", agent.id, round_idx, attempt + 1, exc
            )
            last_error = exc
            if attempt < 2:
                await asyncio.sleep(0.5 * (2**attempt))

    raise AgentFeedbackError(
        f"No genuine feedback received from {agent.id} after 3 attempts: {last_error}"
    ) from last_error


def _generate_fixture_turn(
    agent: UXAgent,
    page_spec: UXPageSpec,
    round_idx: int,
    peer_comments: list[str],
    previous_stance: UXStance | None = None,
    navigation_action: str = "OPEN APPLICATION",
    screenshot_path: str = "",
) -> UXAgentTurn:
    seed_material = f"{agent.id}_{round_idx}_{agent.archetype}_{settings.chorus_seed}"
    stable_seed = int(hashlib.sha256(seed_material.encode()).hexdigest()[:16], 16)
    rng = random.Random(stable_seed)

    # Balance stances based on persona traits rather than pure frustration
    if agent.traits.politeness > 0.5 or agent.traits.tech_savviness > 0.8:
        possible_stances: list[UXStance] = ["supportive", "satisfied", "undecided"]
    elif agent.traits.cynicism > 1.0 or agent.traits.patience < -1.0:
        possible_stances = ["frustrated", "undecided", "abandoned"]
    else:
        possible_stances = ["satisfied", "supportive", "undecided"]

    stance = rng.choice(possible_stances)

    if stance in ["supportive", "satisfied"]:
        score = round(min(10.0, 7.0 + agent.traits.politeness * 1.2 + rng.uniform(0, 2)), 1)
    else:
        score = round(max(1.0, 5.0 - agent.traits.cynicism * 1.5 + rng.uniform(-1, 1)), 1)

    # Extract a peer name if comments exist for interactive peer reference
    peer_speaker = ""
    if peer_comments:
        first_peer = peer_comments[0]
        if ":" in first_peer:
            peer_speaker = first_peer.split(":")[0].strip()

    # Dynamic persona-driven comments referencing the rendered journey step.
    title = page_spec.title or "this site"
    visible_elements = [
        element.text
        for section in page_spec.sections
        for element in section.elements
        if element.text
    ]
    focus = visible_elements[0] if visible_elements else title
    action = navigation_action.split("→", maxsplit=1)[0].strip().title()

    if stance == "supportive":
        templates = [
            f"{action} felt natural; {focus} is immediately clear on {title}.",
            f"I reached {title} without friction and the next choice is obvious.",
            f"I agree with {peer_speaker}; this step feels clear and predictable." if peer_speaker else f"The transition into {title} feels clear and predictable.",
        ]
    elif stance == "satisfied":
        templates = [
            f"{action} brought me to {title}; {focus} gives me enough context.",
            f"This screen follows logically from the previous step.",
            f"I can keep moving through {title} without stopping to decode the layout.",
        ]
    elif stance == "undecided":
        templates = [
            f"I reached {title}, but I am not sure whether {focus} is the intended next step.",
            f"The transition worked, though this screen needs a clearer next action.",
            f"{peer_speaker} has a point; this step needs more context." if peer_speaker else f"I need more context before continuing from {title}.",
        ]
    elif stance == "frustrated":
        templates = [
            f"{action} landed on {title}, but {focus} does not explain what happens next.",
            f"I disagree with {peer_speaker}; this transition feels cramped and unclear." if peer_speaker else f"The transition into {title} lacks a clear orientation cue.",
            f"I had to stop and re-scan {title} before I could continue.",
        ]
    else:  # abandoned
        templates = [
            f"I am leaving at {title}; the journey no longer shows a safe next step.",
            f"After {action.lower()}, I still cannot find the outcome I expected.",
        ]

    comment = rng.choice(templates)
    if stance in {"supportive", "satisfied"}:
        verdict = "good"
        problem_element_ref = None
    elif stance == "undecided":
        verdict = "no_opinion"
        problem_element_ref = None
    else:
        verdict = "problem"
        problem_element_ref = "e1"

    changed_from = None
    if previous_stance and previous_stance != stance:
        changed_from = previous_stance

    return UXAgentTurn(
        agent_id=agent.id,
        agent_name=agent.name,
        archetype=agent.archetype,
        round=round_idx,
        stance=stance,
        usability_score=score,
        comment=comment,
        changed_from_stance=changed_from,
        page_title=page_spec.title,
        page_url=page_spec.url,
        navigation_action=navigation_action,
        verdict=verdict,
        problem_element_ref=problem_element_ref,
        screenshot_path=screenshot_path,
    )
