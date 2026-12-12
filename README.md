# poker-bot

A no-limit hold'em bot for the Warwick AI poker competition, plus the experiment harness used to decide what went into it.

The bot is one file, [`myAI.py`](myAI.py), standard library only. The interesting part is how it was chosen: every change was tested on paired random seeds against a fixed set of opponents, with the plan written down before the results were looked at.

- `myAI.py`: the submitted bot (Mission 9 candidate "M9A")
- [`harness/`](harness): the experiment harness, preregistrations and release records
- `poker/`, `examples/`, `pyproject.toml`: the competition engine and example bots, unchanged from Warwick AI's template. The original competition README is in [`docs/`](docs/WAI_COMPETITION_README.md).

## What the bot does

It estimates its equity by Monte Carlo and compares it with the price the pot is offering.

- **Equity:** the share of the pot it wins against one uniformly random hand per live opponent, using its own hand evaluator (about 7x faster than the engine's, checked against it on 4.6 million hands with 0 mismatches).
- **Facing a bet:** call if `equity >= pot odds + 0.15`, otherwise fold. That 0.15 margin is the single most useful thing the experiments found.
- **Nothing to call:** check.
- **Unopened pot:** min-raise, except postflop with equity >= 0.70, where it raises to the current bet plus the larger of the min-raise and 0.75 x pot.
- **Adaptive min-bet pricing:** the base policy re-raises a postflop minimum bet with any hand, which weak bots fold to. Once its own such re-raises have been seen to fail during a tournament, it prices that spot like any other bet.
- **Two M9A corrections:** (S1) pot odds are computed on the pot *after* refunding the uncalled part of a bet larger than our stack; (G1) on the turn or river in an unopened pot, a hand with equity < 0.45 checks instead of making the min-bet stab.
- **Safety:** one monotonic-clock deadline per decision (the rollout stops and uses the estimate so far), a private `random.Random` seeded from the decision's own inputs (so a decision is a pure function of the state), and any exception falls back to the engine's default action (check if free, else fold). No file access, no diagnostics.

## How it was chosen

The harness ([`harness/README.md`](harness/README.md)) runs reproducible tournaments:

- **Paired seeds.** For a given seed the decks, opponents and seating are identical whatever bot is in the subject seat, so two bots are compared on the same cards. Pairing is verified on every pair, not assumed.
- **Preregistration.** Each mission's hypotheses and decision rules are in `harness/*/PREREGISTRATION*.md`, written before the runs. Screening results are labelled exploratory and never used as evidence. Anything adopted had to be replicated on fresh seeds and then confirmed once on held-out blocks.
- **Correctness first.** Before trusting any number, the self-test checks the harness itself, and the bot's evaluator and decisions are checked against the engine (`harness/m1/RESULTS.md`).

### Headline result (held-out confirmation, 2,000 paired tournaments per field)

The bot's core, "F" (pot-odds call margin 0.15), against the control with the original margin:

| field | score difference | p | finishing place | verdict |
|---|---|---|---|---|
| 13 entrants (the 12 example bots + subject) | +64.7 | 0.0075 | 4.55 vs 5.27 | significant |
| 28 entrants | +142.8 | 0.0031 | 9.45 vs 11.02 | significant |
| `COMPETENT13_M1` (13 entrants, harness-defined opponents) | +70.9 | 0.0036 | 5.21 vs 6.08 | significant |

It improved both peak chips and finishing place, so it is not just a variance effect. A second variant, F2 (adding `RANGE_PCT=30`), did *not* replicate across fields and was dropped. The full ablation table is in [`harness/m1/RESULTS.md`](harness/m1/RESULTS.md).

Runtime on those runs: p99 about 8.5 ms per decision, maximum about 38 ms, with 0 bad actions, fallbacks or guard firings in 4,000 tournaments per field.

### Validation

- The Mission 8 bot (`harness/releases/mission8_adaptive_minbet/`) was checked in a Linux container with the competition's sandbox settings (no network, read-only, all capabilities dropped) and scored 100/100. `score.txt` in this repo also shows 100.
- The M9A changes were confirmed in fresh-block simulation against the Mission 8 bot across nine hold-out populations, and the commit message records a Linux container validation run. I don't have a leaderboard result to report.

## Limits

- The opponents are the 12 bundled example bots and the harness's own candidates. That says how the bot does against those, not against strong human-designed bots.
- Equity assumes opponents hold uniformly random hands. It doesn't model ranges or bet sizing, which is the obvious thing to improve.
- Some experiments are exploratory by design; only the registered, confirmed ones are claimed above.

## What's here and what isn't

This is the lightweight version: code, docs, preregistrations and release sources (about 1.3 MB). The raw per-tournament results (about 3 GB) and experiment data are not included.

The harness was written for Windows/PowerShell and `harness/config.json` has absolute paths to the author's machine plus a pinned engine commit that predates this repo's history rewrite, so the self-test's engine check needs those two settings updated before it will run elsewhere. The code itself is standard library only.

The competition engine is Warwick AI's template. See their README for its terms.
