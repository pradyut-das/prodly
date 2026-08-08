# CHORUS — 5-Hour Implementation Plan

Read this before starting any phase. Do not work ahead. Each phase ends with a **demo-safe checkpoint** — a state where, if the clock stopped right there, we could still walk on stage.

---

## Phase 0 — Skeleton and demo insurance · 0:00 → 0:35

**Goal: be demo-safe 35 minutes in.**

1. `uv init`, install deps, create the module skeleton from `ARCHITECTURE.md`. Every module exists with correct signatures and `raise NotImplementedError`.
2. `chorus/settings.py`, `chorus/models.py` complete from `DATA_CONTRACTS.md`. All models, no logic.
3. `chorus/render.py` — palette constants, `frame()`, `sparkline()`, `stance_bar()`, `panel()`.
4. `chorus/llm.py` with the fixture branch working. Live branch can be a stub.
5. **`chorus backtest price-increase --fixture` renders the full three-beat reveal from a hand-written fixture file.**

✅ **Checkpoint 0:** the money shot runs end to end, offline, from canned data. Everything after this is upgrading fake to real. Commit and tag `demo-safe-0`.

> If you reach 0:35 without this working, stop adding and fix it. Nothing else matters yet.

---

## Phase 1 — Ontology and population · 0:35 → 1:20

1. `ontology.py` + `prompts/ontology.md` — real Sonnet call, structured output into `Ontology`. Push hard on `implicit_promises`; that field carries the demo.
2. `populations/us_consumer.v2.4.1.json` — 8 clusters, real weights and trait distributions, real source corpora. Hand-author it, don't generate it at runtime.
3. `population.py` — load, sample N agents, build the neighbour graph (6 same-cluster + 2 weak ties, seeded).
4. `chorus seed` and `chorus population` render for real.
5. Record fixture responses for both while the API is warm: `CHORUS_RECORD=1 chorus seed ...`

✅ **Checkpoint 1:** `chorus seed fixtures/cases/price-increase/artifact.md` shows a real extracted ontology. Commit `demo-safe-1`.

---

## Phase 2 — The swarm · 1:20 → 2:30

This is the largest block. Guard it.

1. `prompts/persona_react.md` — round 1. Agent sees ontology + own traits + memory anchors. Returns `Reaction`.
2. `swarm.py` — async gather, semaphore 40, retry with backoff, drop-on-fail, round timeout. Test at `--agents 50` first.
3. `prompts/persona_update.md` — rounds 2+. Adds the neighbour block. **Must set `changed_from` when stance moves.**
4. `propagate.py` — seeded neighbour sampling between rounds.
5. Scale test: `--agents 3002 --rounds 5`. Time it. If over 120s, raise concurrency to 60 before reducing agents.

⚠️ **Hard gate at 2:30.** If the swarm is not producing stance flips by then, ship Phase 2 in fixture mode and move on. A working fake cascade beats a broken real one.

✅ **Checkpoint 2:** `chorus run` completes 5 rounds live and `round_5.json` contains non-null `changed_from` values. Commit `demo-safe-2`.

---

## Phase 3 — Objections, backtest scoring, report · 2:30 → 3:30

1. `objections.py` — one Sonnet call over a stratified sample of ~200 reactions, returns ranked `Objection` list with stable `key` values matching the case file.
2. `backtest.py` — Spearman ρ, top-3 hit rate, calibration with bootstrap error bars, decile curve. Plain Python, no scipy.
3. Wire `chorus backtest` to the real pipeline. Fixture path stays intact as fallback.
4. `report.py` + `prompts/report.md` — Opus synthesis. Force-inject the standing limitations if the model omits them.

✅ **Checkpoint 3:** `chorus backtest price-increase` runs **live**, end to end, and the scores are computed rather than canned. This is the winning state. Commit `demo-safe-3`.

---

## Phase 4 — Room and interrogate · 3:30 → 4:15

The interface story. Only start if Checkpoint 3 is green.

1. `chorus room` — `rich.Live` renderer over the existing engine. Reactions stream in, stance bar moves. **No new engine code.**
2. `chorus interrogate` — REPL against one agent, dossier gutter, `/why` and `/dossier`.
3. `chorus registry list` — static table from the three population files. 20 minutes, no more.

✅ **Checkpoint 4:** all seven commands run. Commit `demo-safe-4`.

---

## Phase 5 — Freeze and rehearse · 4:15 → 5:00

**No new code after 4:15. None.**

1. `make smoke` — every command, fixture mode, twice, diffed.
2. Run the full `DEMO_SCRIPT.md` three times at 120x40 on the actual demo machine, on the actual projector if you can get to it.
3. Time it. If over 3 minutes, cut a command, not a beat.
4. Set terminal font size for back-of-room readability. Test from 10 metres.
5. Pre-warm: run every live command once so caches are hot and any auth issue surfaces now.
6. Decide the fixture/live call. Write it down. Default: **`backtest` live, everything else fixture.**

---

## Parallelisation if you have 2–3 people

| Person | Owns |
|---|---|
| A | `llm.py`, `swarm.py`, `propagate.py` — the engine |
| B | `render.py`, all command renderers, the terminal design system |
| C | populations, fixtures, backtest cases, ground-truth collection, demo script |

Person C's work is on the critical path even though it looks like content work. The backtest case with real observed data is what the whole pitch rests on — start it at 0:00, not at 3:00.

Merge discipline: B never touches engine modules, A never touches `render.py`. `models.py` is frozen after Phase 0 — any change needs both A and B to agree.

---

## Cut order if behind

Cut from the bottom, never the top:

```
registry          ← cut first, it's a table
interrogate       ← cut second, nice-to-have
room              ← cut third, run --live covers it
report            ← cut fourth, backtest carries the story
run (live)        ← fall back to fixture
backtest          ← NEVER CUT
```

---

## Things that will go wrong, and the answer

| Failure | Response |
|---|---|
| Rate limits during swarm | Concurrency to 20, agents to 800. Do not cut rounds. |
| Venue wifi dies | `--fixture` on everything. This is why Phase 0 exists. |
| Ontology returns garbage on a judge's document | Have a fallback artifact ready. Offer it as "let's use one we prepared" without apology. |
| Cascade shows no movement | Weak-tie neighbours are missing or the update prompt isn't passing neighbour text. Check `changed_from` first. |
| Report is bland | It's an Opus prompt problem, not a code problem. Give it the flip moments explicitly. |
| Terminal renders wrong on the projector | You tested at 120x40, right? Phase 5 step 2. |
