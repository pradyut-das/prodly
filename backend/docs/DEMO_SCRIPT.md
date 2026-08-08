# CHORUS — Demo Script

**Total: 3 minutes.** Rehearse until you can do it without looking at this.

The structure is deliberate: establish the problem, show the engine working, then **prove it was right**. The proof goes last because it's the thing they'll remember.

---

## 0:00 – 0:20 · The setup

*Terminal already open, cleared, 120x40, large font.*

> "Every product decision, every price change, every policy — you ship it and then you find out. Focus groups take six weeks. A/B tests need traffic. Both are expensive ways to ask one question: how will people react?
>
> CHORUS answers that question in ninety seconds. And unlike everything else in this space, it can prove it's right."

Do not say "AI-powered." Do not say "leveraging LLMs." They know.

---

## 0:20 – 0:50 · Seed

```bash
chorus seed fixtures/cases/price-increase/artifact.md
```

*Ontology panel renders.*

> "This is a real pricing announcement from March. The engine pulls out entities and claims — but the field that matters is **implicit promises**. Nobody objects to what a document says. They object to what it quietly stops promising. Here: *existing customers keep current terms.* That's not written anywhere. It's what people believed."

Point at the screen when you say it. This is where they lean in.

---

## 0:50 – 1:40 · Run

```bash
chorus run fixtures/cases/price-increase/artifact.md --agents 3002 --rounds 5
```

*Live cascade plays. Let it run. Don't talk over the first ten seconds — let them watch it move.*

> "Three thousand agents, sampled from a population fitted to real reaction data. Five rounds.
>
> Here's the part that isn't a survey — each round, agents see what their neighbours said. Watch the opposed band." *(pause, let the bar move)* "That objection was ranked sixth in round one. It's first now. Not because we re-rolled it — because it **spread**."

If the cascade doesn't visibly move, you have a broken build. Do not narrate movement that isn't on screen.

---

## 1:40 – 2:40 · Backtest — **the moment**

```bash
chorus backtest price-increase
```

**Beat 1** — predicted column appears.

> "That's what we predicted, using only the pre-announcement material. Nothing after."

*Pause. Two full seconds. Let them read it.*

**Beat 2** — observed column appears with connector arrows.

> "And that's what actually happened. Real reactions, collected after."

*Pause again. Let them find the crossing lines themselves.*

**Beat 3** — scores land.

> "We had the top objection at number two. Rank correlation 0.71. Calibration 0.892.
>
> This is the thing nobody else in this space does. Every simulation product will tell you what it thinks will happen. None of them will tell you how often they've been right. We score every prediction against reality, and that error updates the population — personas that were right gain weight, ones that were wrong get pruned. The population has a version number and an accuracy curve."

---

## 2:40 – 3:00 · The close

> "Calibrating agent models against real data isn't new — epidemiologists have done it for decades. Doing it over LLM persona space, continuously, at scale — that doesn't exist yet.
>
> What we're building is a callable population. Software can query facts, and compute, and generate. It can't yet ask *what would people do.* That's the primitive."

Stop. Do not add a market slide verbally. Let them ask.

---

## Q&A — prepared answers

**"How do you know this is accurate?"**
> "Five backtest cases, calibration 0.892. That's enough to demonstrate the loop, not enough to claim generalisation. We don't have an out-of-domain number yet — the honest answer is we don't know, and the loop on screen is how we'd find out."

Say this exactly. The temptation to inflate is the single fastest way to lose this room — the judges include Anthropic solutions architects who will recognise a fabricated number.

**"Isn't this just MiroFish / generative agents?"**
> "Same mechanic, different claim. They hand-author personas by prompting and their forecasts can't be checked. Ours are fitted to observed reaction data and carry a measured calibration score. The difference is falsifiability."

**"What's the market?"**
> "We're not competing with market research — that's an $80B services market with bad margins. We're competing with the cost of finding out by shipping. Every A/B test, pilot, soft launch and focus group is latency on one question."

**"Why won't Anthropic just build this?"**
> "The model isn't the moat — the calibration data is. Every prediction we score makes the population better, and that dataset can't be bought or scraped. It compounds per customer."

**"Was that live or canned?"**
> Tell the truth immediately. `meta.json` records `fixture_mode` on every run — offer to show it. Getting caught hedging here costs more than the fixture itself.

---

## Pre-flight checklist

- [ ] Terminal 120x40, font size tested from 10 metres
- [ ] `.env` loaded, API key valid, one live call already made today
- [ ] `make smoke` green
- [ ] Fallback artifact ready if a judge hands you a document that breaks ontology
- [ ] Decided and written down: which commands run live, which run `--fixture`
- [ ] Laptop charged, charger in bag, wifi backup via phone hotspot
- [ ] Run the whole script once, out loud, within the last 30 minutes
