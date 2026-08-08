# CHORUS — CLI Specification

This is the contract. Do not add commands, flags, or output fields not listed here.

## Global

```
chorus [COMMAND] [ARGS] [OPTIONS]
```

**Global options**, available on every command:

| Flag | Default | Effect |
|---|---|---|
| `--fixture` | off | Offline deterministic mode, zero network calls |
| `--seed INT` | `42` | Seeds all randomness |
| `--population TEXT` | `us_consumer.v2.4.1` | Population identifier |
| `--json` | off | Emit machine-readable JSON to stdout, suppress all rendering |
| `--quiet` | off | Suppress animation, print final frame only |
| `--run-dir PATH` | `.chorus/runs` | Where run artifacts are written |

Exit codes: `0` success · `1` user error · `2` engine error · `3` fixture missing.

---

## `chorus seed`

Ingest an artifact and extract its ontology.

```
chorus seed <FILE> [--label TEXT]
```

Accepts `.md`, `.txt`, `.pdf`. Writes `.chorus/runs/<run_id>/ontology.json`.

**Renders** a panel listing extracted entities, stakeholder groups, explicit claims, and — most importantly — **implicit promises**, which are the things people react to when broken.

```
CHORUS ─ us_consumer.v2.4.1 ─────────────────────── ● LIVE 12:34:56Z

┌ ONTOLOGY ────────────────────────────────────────────────────────┐
│  ARTIFACT   pricing_update_mar2026.md          2,104 tokens      │
│                                                                   │
│  ENTITIES              6    STAKEHOLDER GROUPS        4          │
│  EXPLICIT CLAIMS       9    IMPLICIT PROMISES         5          │
│                                                                   │
│  IMPLICIT PROMISES                                                │
│  ▸ existing customers keep current terms                          │
│  ▸ price reflects added value                                     │
│  ▸ changes are announced with notice                              │
└───────────────────────────────────────────────────────────────────┘
  run 7f2a91  ·  0.8s  ·  ontology complete
```

---

## `chorus population`

Inspect the loaded population.

```
chorus population [--show clusters|traits|provenance]
```

Default `clusters`. Renders a table of persona clusters with weight, calibration, and a trait sparkline. `provenance` shows source corpora and document counts.

---

## `chorus run`

The main simulation.

```
chorus run <FILE> [--agents INT] [--rounds INT] [--live/--no-live]
```

| Option | Default |
|---|---|
| `--agents` | `3002` |
| `--rounds` | `5` |
| `--live` | on |

Pipeline: seed → sample agents → R rounds with propagation → cluster objections → write `result.json`.

**Renders** a live frame that updates every round:

```
┌ SIMULATION ──────────────────────────────────────────────────────┐
│  ROUND 4 / 5        AGENTS 2,981 / 3,002        FLIPS THIS ROUND 312 │
│                                                                   │
│  ████████████░░░░░░░░░░░░░░░░████████████████████████████████     │
│  SUPPORT 21.4%      UNDECIDED 23.1%           OPPOSED 55.5%      │
│                                                                   │
│  SUPPORT   ▁▂▃▃▄▄▃▃▂▂▁▁                                          │
│  OPPOSED   ▁▁▂▂▃▄▅▆▇███                                          │
└───────────────────────────────────────────────────────────────────┘
┌ EVENT LOG ───────────────────────────────────────────────────────┐
│  11:42:17  A-19877 flipped  undecided → opposed                   │
│  11:42:15  objection O-12 propagated to 47 agents                 │
│  11:42:12  A-07312 flipped  support → undecided                   │
└───────────────────────────────────────────────────────────────────┘
```

---

## `chorus report`

Synthesise the last run into a readable forecast.

```
chorus report [--run-id TEXT] [--format terminal|markdown]
```

Sections, in this order: executive summary · ranked objections with probabilities · trajectory narrative · key flip moments · confidence bounds and stated limitations.

The confidence section is not optional. It must state the calibration score and the fact that it derives from 5 backtest cases.

---

## `chorus backtest` — **the demo command**

```
chorus backtest <CASE> [--reveal/--no-reveal]
```

Cases live in `fixtures/cases/`. Ship with: `price-increase`, `policy-draft`, `feature-removal`.

Runs the engine on pre-event material only, then reveals ground truth.

**Renders in three beats.** With `--reveal` on (default) it pauses between them for effect:

**Beat 1** — predicted ranking appears.
**Beat 2** — observed ranking appears beside it, with connector arrows showing rank movement.
**Beat 3** — the scores land.

```
┌ BACKTEST ─ SUBSCRIPTION PRICE INCREASE ─ MAR 2026 ───────────────────────────┐
│                                                                               │
│   PREDICTED                              OBSERVED                             │
│   1  Price increase feels arbitrary  .71   ╲╱   1  No grandfathering      .69 │
│   2  No grandfathering for existing  .64   ╱╲   2  Price feels arbitrary  .66 │
│   3  Value didn't change, only cost  .52    ╲   3  Cancellation hostile   .44 │
│   4  Announcement buried in email    .38   ╱    4  Value didn't change    .41 │
│   5  Competitor is now cheaper       .29    │   5  Announcement buried    .22 │
│   6  Cancellation flow is hostile    .17   ╱    6  Competitor cheaper     .11 │
│                                                                               │
│   RANK CORRELATION  0.71      TOP-3 HIT RATE  67%      CALIBRATION  0.892     │
│                                                        ±0.013  ↑ 0.041 v2.3.0 │
└───────────────────────────────────────────────────────────────────────────────┘
```

`--json` emits the full comparison for the deck.

---

## `chorus interrogate`

```
chorus interrogate <AGENT_ID> [--about TEXT]
```

Opens an interactive REPL with one agent. Left gutter shows the agent dossier — cluster, trait values, memory anchors, provenance. The agent answers in character and its stance chip updates if it moves.

`Ctrl-D` exits. `/dossier` reprints traits. `/why` makes the agent explain which trait drove its last answer.

---

## `chorus room`

```
chorus room <FILE> [--agents INT]
```

Live streaming view of reactions arriving as they generate, with the stance bar updating in place. This is `run` with a different renderer — do not duplicate the engine.

---

## `chorus registry`

```
chorus registry list [--domain TEXT]
chorus registry show <POPULATION_ID>
```

`list` renders the table of available populations with version, calibration, updated, pulls, and an accuracy sparkline. `show` expands one with description, source corpora, and calibration history.

Populations are local JSON in `populations/`. There is no network registry — `pull` is deliberately not implemented.

---

## Output file layout

```
.chorus/runs/<run_id>/
  meta.json         run id, timestamps, flags, population version
  ontology.json     FR-1 output
  agents.json       sampled agent roster
  rounds/
    round_1.json    per-agent stance + text for that round
    ...
  objections.json   clustered and ranked
  result.json       everything above, denormalised
  report.md         FR-5 output
```
