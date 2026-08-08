"""Persona Synthesis and Population Generator."""

import random
from chorus.models import UXAgent, UXPersonaTraits

# Ordinary people with jobs, not UX personas. Tuple: (job, tech, patience, cynicism, dark-pattern nose)
# "tech" is genuine comfort with software, not intelligence. Most people sit near zero.
ARCHETYPES = [
    ("dental clinic office manager", -0.8, -0.5, 0.2, 0.3),
    ("freelance graphic designer", 0.6, 0.0, 0.4, 0.8),
    ("high school history teacher", -0.6, 0.9, 0.1, 0.2),
    ("restaurant owner", -0.4, -1.4, 0.7, 0.6),
    ("ICU nurse coming off a night shift", -0.5, -1.0, 0.3, 0.4),
    ("real estate agent", -0.2, -0.9, 0.5, 0.7),
    ("bookkeeper at a small firm", 0.1, 1.2, 0.6, 1.1),
    ("online shop owner who ships from home", 0.3, -0.6, 0.8, 1.0),
    ("construction site supervisor", -1.2, -0.8, 0.4, 0.2),
    ("retired postal worker", -1.6, 1.0, 0.3, 0.5),
    ("hair salon owner", -0.9, -0.7, 0.5, 0.6),
    ("physiotherapist with her own practice", -0.3, 0.2, 0.2, 0.4),
    ("solo-practice lawyer", 0.2, 0.4, 1.3, 1.5),
    ("long-haul truck driver", -1.1, -0.3, 0.6, 0.3),
    ("nonprofit programme coordinator", -0.1, 0.6, 0.2, 0.5),
    ("HR manager at a 200-person company", 0.0, 0.1, 0.4, 0.9),
    ("farmer running a family operation", -1.3, 0.7, 0.5, 0.3),
    ("community pharmacist", -0.2, 0.3, 0.4, 0.8),
    ("gym owner", -0.7, -1.1, 0.6, 0.5),
    ("wedding photographer", 0.4, -0.4, 0.3, 0.7),
    ("primary school admin assistant", -1.0, 0.8, 0.1, 0.3),
    ("plumber running his own callouts", -1.4, -0.6, 0.7, 0.4),
    ("university student working part-time", 0.5, -1.2, 0.4, 0.6),
    ("insurance claims adjuster", -0.1, 0.5, 0.9, 1.0),
]

# Everyone in this room just watched the product presented live on stage. What
# differs is what each of them took away from that presentation, and that is the
# expectation the app itself is then judged against as they try it themselves.
ARRIVAL_CONTEXTS = [
    # --- convinced by the demo ---
    ("watched the whole presentation and found the main idea genuinely useful",
     "the thing that impressed you in the demo, working the same way in your own hands"),
    ("liked the demo enough to want to try the exact flow that was shown on stage",
     "to reproduce the on-stage flow yourself without being told how again"),
    ("were sold by one specific feature in the talk and are here only for that",
     "that one feature, findable without wading through everything else"),

    # --- partially convinced ---
    ("followed most of the presentation but lost the thread halfway through",
     "the app itself to explain the part of the talk you missed"),
    ("thought the demo looked polished but suspect it was a happy path",
     "the same result outside the rehearsed demo path"),
    ("caught the pitch but never saw what the product actually looks like inside",
     "the real interface behind the slides"),
    ("watched from the back and mostly heard the claims, not the details",
     "the details the talk skipped over"),

    # --- skeptical after the demo ---
    ("sat through the talk unconvinced this solves a problem you actually have",
     "evidence it does something you would use, not just something impressive"),
    ("have seen three presentations like this before and none of the products held up",
     "the app holding up now that nobody is driving it for you"),
    ("thought the presenter glossed over the hard part on purpose",
     "the hard part, tried yourself, unsupervised"),

    # --- evaluating on behalf of others ---
    ("are here to decide whether your team should adopt what was just presented",
     "enough to defend a yes or a no when you are asked afterwards"),
    ("will be asked for a verdict the moment you walk out of this room",
     "a fast, defensible opinion formed from actually using it"),
    ("came for the presentation because a colleague could not, and owe them a summary",
     "a clear picture of what it is and whether it is worth their time"),

    # --- practical / hands-on ---
    ("are trying it on your own device right after the demo, side by side with the slides",
     "the app to match what was just shown, with no surprises"),
    ("want to see how it behaves when you do something the presenter never demonstrated",
     "sensible behaviour off the demo path"),
    ("are checking whether it fits the way you already work before you get excited",
     "a fit with your existing workflow, not a new one to learn"),
    ("only half paid attention and are working it out from the interface alone",
     "an interface that explains itself without the presenter narrating"),
]

# Where they are while trying it: in the room, straight after the presentation.
SESSION_CONTEXTS = [
    "on your laptop in the audience, straight after the presentation",
    "on your phone in your seat, screen small and hands cramped",
    "on your laptop with the presentation slides still open in another tab",
    "on conference wifi that is buckling under everyone else in the room",
    "in the back row where you never saw the demo screen clearly",
    "with your laptop half closed because the next talk is about to start",
    "sitting next to a colleague who is trying the same app and comparing notes",
    "on an older work laptop where heavy pages stutter",
    "taking notes for a write-up at the same time as clicking through",
    "with about five minutes before you have to leave the room",
]

NAMES = [
    "Alex Chen", "Jordan Taylor", "Sam Rivera", "Morgan Vance",
    "Casey Wright", "Taylor Reed", "Riley Brooks", "Dakota Hayes",
    "Quinn Sterling", "Avery Morgan", "Reese Parker", "Skyler Cole"
]

def generate_population(n: int = 10, seed: int = 42) -> list[UXAgent]:
    """Generates N realistic, non-hardcoded agents with 30-parameter persona trait vectors."""
    rng = random.Random(seed)
    agents: list[UXAgent] = []

    for i in range(n):
        agent_id = f"AGT_{i+1:02d}"
        name = NAMES[i % len(NAMES)] if i < len(NAMES) else f"User_{i+1:02d}"
        
        # Pick a base archetype tuple with small Gaussian noise added
        archetype_name, base_tech, base_patience, base_cynicism, base_dark_sensitivity = (
            ARCHETYPES[i % len(ARCHETYPES)]
        )
        
        # Add random noise to make each individual unique
        def clamp_trait(val: float) -> float:
            return round(max(-2.0, min(2.0, val + rng.gauss(0, 0.3))), 2)

        tech_savviness = clamp_trait(base_tech)
        patience = clamp_trait(base_patience)
        cynicism = clamp_trait(base_cynicism)
        dark_pattern_sensitivity = clamp_trait(base_dark_sensitivity)

        # Correlated dependent traits
        # Low tech savviness -> Low visual noise tolerance & low jargon comprehension
        visual_noise_tolerance = clamp_trait(tech_savviness * 0.7)
        jargon_comprehension = clamp_trait(tech_savviness * 0.8)

        # Low patience -> High clutter frustration & high signup wall intolerance
        clutter_frustration = clamp_trait(-patience * 0.8)
        signup_wall_intolerance = clamp_trait(-patience * 0.9)

        # High cynicism -> High snark & low politeness
        snark_level = clamp_trait(cynicism * 0.6)
        politeness = clamp_trait(-cynicism * 0.5)

        traits = UXPersonaTraits(
            tech_savviness=tech_savviness,
            patience=patience,
            cynicism=cynicism,
            dark_pattern_sensitivity=dark_pattern_sensitivity,
            visual_noise_tolerance=visual_noise_tolerance,
            jargon_comprehension=jargon_comprehension,
            clutter_frustration=clutter_frustration,
            signup_wall_intolerance=signup_wall_intolerance,
            snark_level=snark_level,
            politeness=politeness,
            agreeableness=clamp_trait(politeness * 0.6),
            impulsivity=clamp_trait(-patience * 0.5),
            emotional_reactivity=clamp_trait(snark_level * 0.4),
            feature_curiosity=clamp_trait(tech_savviness * 0.5),
            keyboard_bias=clamp_trait(tech_savviness * 0.6),
            attention_span=clamp_trait(patience * 0.7),
            reading_thoroughness=clamp_trait(patience * 0.8),
            reading_speed=clamp_trait(tech_savviness * 0.5),
            claim_skepticism=clamp_trait(cynicism * 0.8),
            price_sensitivity=clamp_trait(cynicism * 0.4),
            privacy_concern=clamp_trait(dark_pattern_sensitivity * 0.8),
            accessibility_dependence=clamp_trait(-tech_savviness * 0.3),
            risk_aversion=clamp_trait(cynicism * 0.5),
            brand_loyalty=clamp_trait(-cynicism * 0.4),
            directness=clamp_trait(snark_level * 0.7),
            verbosity=clamp_trait(patience * 0.3),
            argumentativeness=clamp_trait(cynicism * 0.6),
            constructiveness=clamp_trait(politeness * 0.7),
            peer_susceptibility=clamp_trait(-cynicism * 0.5),
            ad_blindness=clamp_trait(tech_savviness * 0.6),
            slow_load_intolerance=clamp_trait(-patience * 0.8),
        )

        arrival_context, arrival_expectation = ARRIVAL_CONTEXTS[
            rng.randrange(len(ARRIVAL_CONTEXTS))
        ]
        session_context = SESSION_CONTEXTS[rng.randrange(len(SESSION_CONTEXTS))]

        agents.append(
            UXAgent(
                id=agent_id,
                name=name,
                archetype=archetype_name,
                traits=traits,
                neighbors=[],
                arrival_context=arrival_context,
                arrival_expectation=arrival_expectation,
                session_context=session_context,
            )
        )

    # Assign Small-World / Ring Topology Neighbors (2-3 neighbors per agent)
    num_agents = len(agents)
    for idx, agent in enumerate(agents):
        prev_idx = (idx - 1) % num_agents
        next_idx = (idx + 1) % num_agents
        random_far_idx = (idx + num_agents // 2) % num_agents
        agent.neighbors = [agents[prev_idx].id, agents[next_idx].id, agents[random_far_idx].id]

    return agents
