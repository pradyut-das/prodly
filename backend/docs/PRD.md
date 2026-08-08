# CHORUS — Product Requirements

**Version** 0.1 · **Status** hackathon build · **Build window** 5 hours

---

## 1. The problem

Software can query facts, compute, and generate text. No software can reliably answer **"how will people react to this?"**

Every price change, product launch, policy draft, feature and message is shipped into uncertainty and validated after the fact. The existing ways to reduce that uncertainty are all slow, expensive, or both:

| Method | Cost | Latency | Problem |
|---|---|---|---|
| Focus group | $15–50k | 3–6 weeks | n=12, moderator bias |
| Survey panel | $5–30k | 1–3 weeks | Stated preference ≠ revealed |
| A/B test | Eng time | 2–8 weeks | Needs traffic, only tests what you built |
| Soft launch | Reputation | Permanent | You find out by being wrong in public |

The common structure: all four are expensive ways to ask one question, and all four require the thing to already exist.

## 2. What CHORUS is

A CLI that turns any artifact — a launch brief, a pricing memo, a policy draft, a press release — into a simulated reaction from a calibrated synthetic population, in under two minutes.

The output is not an essay. It is a **ranked list of specific objections with probabilities**, plus the trajectory showing how those objections spread through the population over rounds.

## 3. What makes it defensible

Existing agent-simulation work (Stanford generative agents, AgentSociety, and commercial products like MiroFish) hand-authors personas by prompting, and produces forecasts that cannot be checked.

CHORUS differs on one axis: **the population is fitted to real observed reaction data and carries a measured calibration score.**

- Personas are derived from reaction corpora, not imagined.
- Every prediction is scored against what actually happened when ground truth arrives.
- That error updates persona weights — personas that predicted correctly gain weight, personas that didn't lose it or get pruned.
- The population has a version number and a published accuracy curve.

Be precise about the novelty claim: calibrating agent-based models against observed data is old and standard in epidemiology and economics. Doing it over **LLM persona space, continuously, at scale** is what doesn't exist.

## 4. Users

| User | Job | Command they live in |
|---|---|---|
| Product lead | "Will this pricing change blow up?" | `chorus run` |
| Comms / policy | "What's the objection we haven't answered?" | `chorus report` |
| Researcher | "Is this engine actually accurate?" | `chorus backtest` |
| Platform team | "Give me a population for our market" | `chorus registry` |

## 5. Core loop

```
seed → ontology → population → swarm rounds → propagation → objection ranking → report
                       ↑                                                          │
                       └──────────── calibration update ←── observed outcome ─────┘
```

The upward arrow is the product. Everything else is table stakes.

## 6. Functional requirements

### FR-1 Ingest
Accept a `.md`, `.txt`, or `.pdf` file as the artifact under test. Extract an **ontology**: entities, stakeholder groups, claims, stated commitments, and implicit promises.

### FR-2 Population
Load a versioned population. Each population is a set of persona clusters, each with a name, weight, calibration score, and a five-axis trait distribution (incentive, prior exposure, risk tolerance, platform norm, language). Sample N concrete agents from those distributions.

### FR-3 Simulate
Run R rounds. In round 1 each agent reacts to the artifact alone. In rounds 2+ each agent sees a seeded sample of its neighbours' reactions from the prior round and may update its stance. **Stance changes must be caused by exposure to other agents, not by re-rolling.** This is the difference between a simulation and a survey.

### FR-4 Rank objections
Cluster the free-text reactions into distinct objections. Rank by the share of population holding each. Output probability per objection.

### FR-5 Report
One synthesis call producing: executive summary, ranked objections with probabilities, the trajectory narrative, key stance-flip moments, and explicit confidence bounds.

### FR-6 Backtest — **highest priority**
Given a case with known ground truth, run the engine on the pre-event material only, then compare the predicted objection ranking against the observed one. Compute and display:
- Rank correlation between predicted and observed
- Top-3 hit rate
- Calibration score with error bars
- A calibration curve, predicted probability vs observed frequency

### FR-7 Interrogate
Pull a single agent out of the population by ID and hold a conversation with it. The agent answers in character, grounded in its traits and memory anchors.

### FR-8 Room
A live TUI where reactions stream in as they generate, with the stance distribution updating in place.

### FR-9 Registry
List available populations with versions, calibration scores, and accuracy trend.

## 7. Non-functional requirements

- **NFR-1** Every command runs offline and deterministically with `--fixture`.
- **NFR-2** A 3,002-agent, 5-round run completes in under 120 seconds live.
- **NFR-3** Partial failure is non-fatal. A round completing with 96% of agents is a success.
- **NFR-4** Renders correctly at 120x40.
- **NFR-5** Cost per full run under $3 at Haiku pricing.

## 8. Explicit non-goals

No web UI. No API. No database. No auth. No multi-user. No population *training* pipeline — populations are pre-built artifacts loaded from disk. No real corpus ingestion at scale; the demo uses three pre-built populations.

## 9. Success criteria for the hackathon

1. `chorus backtest price-increase` runs live in front of judges and shows a re-ranking that makes the point.
2. A judge can hand us an arbitrary document and `chorus run` produces plausible, specific objections on it.
3. When asked "how do you know this is accurate", we point at a number on screen rather than telling a story.
4. Nothing crashes.

## 10. Honest limitations — say these out loud

Do not hide these; a technical judge will find them and the credibility cost of being caught exceeds the cost of admitting them.

- Calibration is measured on 5 backtest cases. That is enough to demonstrate the loop, not enough to claim generalisation.
- Populations are derived from English-language public corpora and inherit their sampling bias.
- We have no out-of-domain accuracy number. The honest answer to "how does it do on an unseen domain" is "we don't know yet — here is the loop that would tell us."
