# Programme O2 - pre-registration (written 2026-10-27 before ANY tournament of block ovn2dev was played)

Hashed into `ledger.jsonl` (event `overnight_plan_o2`) before the first O2 run. O2 is an EXPERIMENTAL follow-up to O1: it can produce candidates that are labelled "experimental, not confirmed" unless the optional confirmation below completes.

## Question and control
O1 (stage 2 on fresh seeds) found that W = `cand:ovn_potodds?VALUE_EQ=0.7` (postflop, first to act, equity >= 0.7 -> raise 0.75 pot instead of a min-raise) beats F by +240 / +486 / +292 score (EX13 / DUP28 / COMPETENT13_M1); its held-out confirmation runs in parallel with the preparation of this plan. O2 asks whether single-factor refinements of bet sizing, thresholds, opening gate or margin improve on W. **Control = W** (id `ovn_potodds+VALUE_EQ=0.7-fb68e5481b6c`). Metric: mean tournament score, paired by seed.

## Arms (9; labels in `overnight/arms2.json`, bots/ovn2_potodds.py, defaults = F, proven by analysis/verify_ovn2.py)
`VALUE_EQ=0.7,MINRAISE_REL=1.0` (combination with the open gate); `VALUE_EQ=0.7,VALUE_FRAC=1.0`; `VALUE_EQ=0.7,VALUE2_EQ=0.85,VALUE2_FRAC=1.0` (second, larger tier); `VALUE_EQ=0.7,VALUE_PRE_EQ=0.6` (preflop raise to 3 big blinds with equity >= 0.6); `VALUE_EQ=0.6`; `VALUE_EQ=0.8`; `VALUE_EQ=0.7,VALUE_FRAC=0.5`; `VALUE_EQ=0.7,MARGIN=0.1`; `VALUE_EQ=0.7,MARGIN=0.2`.

## Rules (same as O1, with W as control)
* Block `ovn2dev` (never used before). **Screen** (`experiment ovn2_screen`): EX13 and COMPETENT13_M1, seeds 0..799. Pooled Z = (z_EX13 + z_COMP)/sqrt(2) of arm minus W; advance the top 4 arms with Z >= 1.2816, no field z < -1.96, clean health (no bad action, fallback, load error or virtual timeout; a guard firing counts only if the arm's slowest decision reached 250 ms). None advances -> W stays the best candidate.
* **Stage 2** (fresh seeds, `experiment ovn2_stage2`): advancing arms and W on EX13 k 800..1799, DUP28 k 0..1199, COMPETENT13_M1 k 800..1399. An arm is stage-2 better iff pooled Stouffer Z (3 fields) >= z(1 - 0.05/K), >= 2 of 3 fields positive, no field z < -1.96, clean health. Only the arm with the largest Z can be taken forward (ties: smaller change); no further combinations.
* **Confirmation (optional, only if at least 60 minutes remain before the report deadline at that moment):** one-shot registered windows on fresh blocks `confirmi` (EX13, 1500), `confirmj` (DUP28, 1500), `confirmk` (COMPETENT13_M1, 1000), arm vs W, alpha 0.05, adopt iff pooled Z >= 1.645, >= 2 of 3 fields positive, none significantly negative, clean health. If it cannot run, the arm is reported as "stage-2 better, experimental, NOT confirmed" and W (or F if W fails its confirmation) stays the validated candidate.
* The independent verifier `analysis/verify_raw.py` recomputes every decision from the raw rows.

## Expectation (stated in advance)
Refinements of an already large effect are likely small (screen SE about 25-45 points per field); most arms will not advance, and a detected gain will need confirmation before it means anything. The combination with the open gate is the most likely to show an additive gain (the O1 stage-2 gains of the open gate alone were +109 / +211 / +142 against F).

## What this does not show
Same limits as O1: opponents are the bundled examples, harness bots and synthetic archetypes, not the real field; no real sandbox run; screen results are never evidence.
