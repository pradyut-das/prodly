# CHORUS — Architecture

## Module map

```
chorus/
  cli.py          Typer app, one function per command, no logic
  settings.py     Pydantic settings from env, the fixture flag lives here
  models.py       Every Pydantic model, single source of truth
  llm.py          THE ONLY place that imports anthropic
  ontology.py     FR-1  artifact → Ontology
  population.py   FR-2  load population, sample agents
  swarm.py        FR-3  one round of N parallel agent reactions
  propagate.py    FR-3  neighbour sampling + stance update between rounds
  objections.py   FR-4  cluster reactions → ranked objections
  report.py       FR-5  synthesis
  backtest.py     FR-6  scoring: rank correlation, hit rate, calibration
  interrogate.py  FR-7  single-agent REPL
  render.py       ALL terminal output
  prompts/
    ontology.md
    persona_react.md
    persona_update.md
    cluster_objections.md
    report.md
    interrogate.md
populations/
  us_consumer.v2.4.1.json
  in_tier2_fintech.v3.1.0.json
  eu_policy_gdpr.v1.8.2.json
fixtures/
  cases/          backtest cases with ground truth
  responses/      recorded model responses for fixture mode
```

## The critical path

```
artifact.md
    │
    ▼ ontology.py ─── 1 × Sonnet call
Ontology { entities, groups, claims, implicit_promises }
    │
    ▼ population.py ─── 0 model calls, pure sampling
[Agent × 3002]  each with traits, cluster, memory anchors
    │
    ▼ swarm.py round 1 ─── 3002 × Haiku, concurrency 40
[Reaction × 3002]  { agent_id, stance, text, intensity }
    │
    ▼ propagate.py ─── 0 model calls
each agent gets a seeded sample of 8 neighbour reactions
    │
    ▼ swarm.py rounds 2..5 ─── 3002 × Haiku each round
stance may flip BECAUSE of what neighbours said
    │
    ▼ objections.py ─── 1 × Sonnet call over sampled reactions
[Objection × ~6]  ranked, with population share
    │
    ▼ report.py ─── 1 × Opus call
report.md
```

Total model calls for a default run: `3002 × 5 + 3 ≈ 15,013`, of which 15,010 are Haiku.

## Why propagation is the whole point

A survey asks N people independently and aggregates. A simulation lets the answers influence each other.

The implementation difference is one line of context in the round-2+ prompt:

```
Here is what 8 people in your network said last round:
{neighbour_reactions}

Does this change your view? You may keep your position or move.
```

**This must be visible in the demo.** The judge needs to see an objection that was rank 6 in round 1 climb to rank 1 by round 5 because it spread. If your cascade doesn't show movement, the simulation isn't working — do not paper over it with a nicer chart.

### Neighbour selection

Build a static watts-strogatz-ish graph once at sampling time, seeded. Each agent has 8 neighbours: 6 from its own cluster (homophily) and 2 random across clusters (weak ties). Weak ties are what let an objection jump clusters — without them nothing cascades and every round looks identical.

## Concurrency

```python
sem = asyncio.Semaphore(settings.max_concurrency)  # 40

async def one_agent(agent, context):
    async with sem:
        for attempt in range(3):
            try:
                return await llm.complete(...)
            except RateLimitError:
                await asyncio.sleep(2 ** attempt + random.random())
        return None  # dropped, NOT fatal

results = await asyncio.gather(*[one_agent(a, ctx) for a in agents])
reactions = [r for r in results if r is not None]
```

Round succeeds if `len(reactions) / len(agents) > 0.90`. Below that, retry the round once, then proceed with a warning banner.

## Cost and time budget

| Stage | Calls | Model | Est. time | Est. cost |
|---|---|---|---|---|
| Ontology | 1 | Sonnet | 4s | $0.01 |
| Swarm × 5 rounds | 15,010 | Haiku | ~85s @ conc. 40 | ~$2.10 |
| Objection clustering | 1 | Sonnet | 6s | $0.02 |
| Report | 1 | Opus | 15s | $0.12 |
| **Total** | | | **~110s** | **~$2.25** |

If you are near the time budget on the day, drop `--agents` to 800 rather than dropping rounds. Rounds are where the cascade lives; agent count only affects the smoothness of the distribution.

## Calibration scoring — `backtest.py`

Given `predicted: list[Objection]` and `observed: list[ObservedObjection]`:

1. **Rank correlation** — Spearman's ρ over the matched objection set. Match by semantic key, not string equality; the case file provides the mapping so no model call is needed.
2. **Top-3 hit rate** — `|predicted_top3 ∩ observed_top3| / 3`.
3. **Calibration** — bin predicted probabilities into deciles, compute mean observed frequency per bin, report `1 - mean(|predicted - observed|)`. Error bars from bootstrap over 200 resamples, seeded.
4. **Calibration curve** — the decile bins, for the terminal chart.

Implement these with plain Python and `statistics`. Do not pull in scipy for one correlation.

## Fixture mode boundary

```
              settings.fixture_mode
                       │
         ┌─────────────┴─────────────┐
         ▼                           ▼
  fixtures/responses/          AsyncAnthropic
         │                           │
         └─────────────┬─────────────┘
                       ▼
                  llm.complete()
                       │
              everything downstream
              is identical either way
```

Nothing above `llm.py` knows which mode it is in. That property is what makes the demo safe — and it only holds if no other module ever imports the SDK.
