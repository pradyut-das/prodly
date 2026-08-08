# CHORUS — Data Contracts

Every model below lives in `chorus/models.py` as a Pydantic v2 class. Field names here are exact — the renderer, the fixtures and the `--json` output all depend on them.

## Trait axes — fixed, five, in this order

```
incentive · prior_exposure · risk_tolerance · platform_norm · language_register
```

All are floats in `[-2.0, 2.0]`. Never add a sixth axis; the renderer, the population files and the fixtures all assume five.

---

## Ontology

```python
class ImplicitPromise(BaseModel):
    text: str
    breaks_if: str          # the condition under which people feel betrayed

class Ontology(BaseModel):
    artifact_path: str
    artifact_label: str
    token_count: int
    entities: list[str]
    stakeholder_groups: list[str]
    explicit_claims: list[str]
    implicit_promises: list[ImplicitPromise]
```

`implicit_promises` is the highest-value field. People rarely object to what a document says; they object to what it quietly stops promising.

---

## Population and Agent

```python
class TraitDistribution(BaseModel):
    mean: float
    std: float

class PersonaCluster(BaseModel):
    id: str                 # "civic_skeptics"
    name: str               # "Civic Skeptics"
    weight: float           # shares across clusters sum to 1.0
    calibration: float      # 0..1, measured, not asserted
    traits: dict[str, TraitDistribution]   # keys = the five axes
    memory_anchor_pool: list[str]

class SourceCorpus(BaseModel):
    name: str
    doc_count: int
    collected: str          # ISO date

class Population(BaseModel):
    id: str                 # "us_consumer"
    version: str            # "v2.4.1"
    universe_size: int      # 312_842_119
    calibration: float      # 0.892
    calibration_error: float # 0.013
    clusters: list[PersonaCluster]
    sources: list[SourceCorpus]
    calibration_history: list[tuple[str, float]]   # (version, score)

class Agent(BaseModel):
    id: str                 # "A-0001", zero-padded to 4
    cluster_id: str
    traits: dict[str, float]
    memory_anchors: list[str]      # 2-4 sampled from the cluster pool
    neighbours: list[str]          # 8 agent ids, set at sampling time
```

`Population.id` and `version` combine to the display chip: `us_consumer.v2.4.1`.

---

## Simulation

```python
Stance = Literal["support", "undecided", "opposed"]

class Reaction(BaseModel):
    agent_id: str
    round: int
    stance: Stance
    text: str               # <= 200 chars, first person, in character
    intensity: float        # 0..1, how strongly held
    driven_by: str          # which trait or memory anchor dominated
    changed_from: Stance | None   # None in round 1

class Round(BaseModel):
    index: int
    reactions: list[Reaction]
    stance_counts: dict[Stance, int]
    flips: int
    completion_rate: float  # reactions / agents attempted
```

`changed_from` is what powers the cascade visualisation. If it is always `None` after round 1, propagation is broken.

---

## Objections

```python
class Objection(BaseModel):
    id: str                 # "O-01"
    key: str                # stable semantic key for backtest matching
    text: str               # "No grandfathering for existing users"
    probability: float      # 0..1, share of population holding it
    first_seen_round: int
    peak_round: int
    carrier_clusters: list[str]
    representative_quotes: list[str]   # 3 verbatim agent reactions
```

`key` is the join column against ground truth. Case files supply the same keys, so backtest matching needs no model call and no fuzzy string logic.

---

## Report

```python
class Report(BaseModel):
    run_id: str
    executive_summary: str
    objections: list[Objection]
    trajectory: str                 # narrative of how it unfolded
    flip_moments: list[str]
    confidence: str
    limitations: list[str]          # NEVER empty
    population_id: str
    population_calibration: float
```

`limitations` must never serialise as an empty list. If the model returns none, the code inserts the three standing limitations from PRD §10.

---

## Backtest

```python
class ObservedObjection(BaseModel):
    key: str
    text: str
    observed_share: float
    source_url: str | None          # where ground truth came from

class BacktestCase(BaseModel):
    id: str                         # "price-increase"
    title: str                      # "Subscription Price Increase"
    event_date: str
    pre_event_artifact: str         # path, the ONLY thing the engine sees
    observed: list[ObservedObjection]
    ground_truth_note: str          # how observation was collected

class BacktestResult(BaseModel):
    case_id: str
    predicted: list[Objection]
    observed: list[ObservedObjection]
    rank_correlation: float
    top3_hit_rate: float
    calibration: float
    calibration_error: float
    calibration_curve: list[tuple[float, float]]   # (predicted_bin, observed_freq)
    rank_movement: dict[str, int]   # key -> positions moved, +ve = rose
```

`rank_movement` drives the connector arrows in the backtest render. Keys that moved more than two positions draw in vermillion; the rest in dim.

---

## Run metadata

```python
class RunMeta(BaseModel):
    run_id: str             # 6 hex chars, seeded
    started_at: str
    population_id: str
    population_version: str
    agents_requested: int
    agents_completed: int
    rounds: int
    fixture_mode: bool
    seed: int
    model_routing: dict[str, str]
```

`fixture_mode` is written to disk on every run. If a judge asks whether the demo was live, the answer is in the file — do not be in a position where you have to remember.
