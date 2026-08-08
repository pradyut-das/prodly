"""Pydantic models for CHORUS UX Swarm."""

from typing import Literal
from pydantic import BaseModel, Field

UXStance = Literal["supportive", "satisfied", "undecided", "frustrated", "abandoned"]
UXVerdict = Literal["good", "problem", "no_opinion"]

class UXElement(BaseModel):
    id: str
    tag: str
    text: str
    is_interactive: bool = True
    prominence: str = "MEDIUM"  # "HIGH", "MEDIUM", "LOW"
    position: str = "above_fold"  # "above_fold", "below_fold"
    aria_label: str | None = None
    flags: list[str] = Field(default_factory=list)  # e.g., ["dark_pattern", "hidden_cancel", "high_jargon"]

class UXViewportSection(BaseModel):
    name: str  # e.g. "Hero Header", "Signup Form", "Footer"
    position: str  # "above_fold", "below_fold"
    prominence: str  # "HIGH", "MEDIUM", "LOW"
    elements: list[UXElement] = Field(default_factory=list)

class UXPageSpec(BaseModel):
    url: str
    title: str
    domain: str
    sections: list[UXViewportSection] = Field(default_factory=list)
    text_content_summary: str
    visual_noise_score: float  # 0.0 (clean) to 1.0 (cluttered)
    detected_dark_patterns: list[str] = Field(default_factory=list)

class UXPersonaTraits(BaseModel):
    # Personality & Temperament
    politeness: float = 0.0
    patience: float = 0.0
    cynicism: float = 0.0
    agreeableness: float = 0.0
    impulsivity: float = 0.0
    emotional_reactivity: float = 0.0

    # Tech & Digital Literacy
    tech_savviness: float = 0.0
    visual_noise_tolerance: float = 0.0
    jargon_comprehension: float = 0.0
    feature_curiosity: float = 0.0
    keyboard_bias: float = 0.0

    # Cognitive Habits
    attention_span: float = 0.0
    reading_thoroughness: float = 0.0
    reading_speed: float = 0.0
    claim_skepticism: float = 0.0
    dark_pattern_sensitivity: float = 0.0

    # Demographics & Needs
    price_sensitivity: float = 0.0
    privacy_concern: float = 0.0
    accessibility_dependence: float = 0.0
    risk_aversion: float = 0.0
    brand_loyalty: float = 0.0

    # Communication Style
    directness: float = 0.0
    verbosity: float = 0.0
    snark_level: float = 0.0
    argumentativeness: float = 0.0
    constructiveness: float = 0.0
    peer_susceptibility: float = 0.0

    # Frustration Triggers
    clutter_frustration: float = 0.0
    signup_wall_intolerance: float = 0.0
    ad_blindness: float = 0.0
    slow_load_intolerance: float = 0.0

    def to_summary(self) -> str:
        top_positive = [k for k, v in self.model_dump().items() if v > 1.0][:3]
        top_negative = [k for k, v in self.model_dump().items() if v < -1.0][:3]
        pos_str = ", ".join(top_positive) if top_positive else "balanced"
        neg_str = ", ".join(top_negative) if top_negative else "balanced"
        return f"High in [{pos_str}]; Low in [{neg_str}]"

class UXAgent(BaseModel):
    id: str  # e.g., "AGT_01"
    name: str
    archetype: str  # e.g. "Impatient Novice", "Skeptical Power User"
    traits: UXPersonaTraits
    neighbors: list[str] = Field(default_factory=list)  # peer agent IDs
    arrival_context: str = ""  # how they got here + what they were promised
    arrival_expectation: str = ""  # what they expect to find as a result
    session_context: str = ""  # device / situation they are in while using it

class UXAgentAction(BaseModel):
    agent_id: str
    target_section: str
    target_element_id: str | None = None
    action_type: str  # "click", "inspect", "scroll", "ignore"
    reasoning: str

class UXAgentTurn(BaseModel):
    agent_id: str
    agent_name: str
    archetype: str
    round: int
    stance: UXStance
    usability_score: float  # 1.0 to 10.0
    comment: str  # Full unaggregated persona feedback
    target_element_id: str | None = None
    changed_from_stance: UXStance | None = None
    page_title: str = ""
    page_url: str = ""
    navigation_action: str = ""
    verdict: UXVerdict = "no_opinion"
    problem_element_ref: str | None = None
    screenshot_path: str = ""  # annotated capture, for the report
    viewed_screenshot_path: str = ""  # the clean render the persona actually judged
    next_action: str = "click"  # click | type_and_search | go_back | scroll_down
    next_target: str | None = None  # element ref they chose
    next_input: str | None = None  # what they typed, if searching
    is_leaving: bool = False  # they closed the tab, and will not be back this run
    leave_reason: str | None = None
    question_for_owner: str | None = None  # question the CLI should put to the human
    reply_to_agent: str | None = None  # peer name this turn is answering
    message_to_peers: str | None = None  # what they say to their cluster

class UXRound(BaseModel):
    index: int
    turns: list[UXAgentTurn] = Field(default_factory=list)
    stance_counts: dict[UXStance, int] = Field(default_factory=dict)
    flips: int = 0
    completion_rate: float = 1.0

class UXObjection(BaseModel):
    id: str  # "OBJ-1"
    title: str
    share: float  # percentage of population holding this objection
    severity: str  # "CRITICAL", "HIGH", "MEDIUM", "LOW"
    carrier_archetypes: list[str] = Field(default_factory=list)
    quotes: list[str] = Field(default_factory=list)

class UXRunSummary(BaseModel):
    run_id: str
    url: str
    total_rounds: int
    population_size: int
    final_stance_distribution: dict[UXStance, int]
    top_objections: list[UXObjection]
    overall_usability_score: float  # 1.0 to 10.0
    key_takeaway: str
    feedback_source: Literal["live_model", "fixture"] = "fixture"
    raw_feedback: list[UXAgentTurn] = Field(default_factory=list)
    depth_reached: dict[str, int] = Field(default_factory=dict)  # agent id -> screens seen
    dropoff_by_round: dict[int, int] = Field(default_factory=dict)  # round -> still exploring
    leave_reasons: list[str] = Field(default_factory=list)
    run_dir: str = ""
