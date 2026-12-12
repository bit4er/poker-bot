# M1 ablation plan (written BEFORE any M1 strategy outcome was looked at)

Status when written: `bots/m1_potodds.py` exists; its evaluator is proven equal to the engine's (reports/m1_evaluator_verification.txt)
and the first parity runs show identical decisions to the M0 `potodds_minraise` (reports/m1_parity.txt). **No tournament involving a
variant of `m1_potodds` has been played.** This file's SHA-256 is recorded in `ledger.jsonl` (event `m1_plan`) before the first screening run.

## Question and primary metric

Which one-factor changes to the control `cand:m1_potodds` (defaults = the M0 `potodds_minraise` policy) raise the tournament score?
**Primary metric: mean tournament score `peak + 10 x (N + 1 - place)`, paired by seed** (variant minus control, same seed, same seat,
same opponents), read from `Tournament.standings()`. Secondary, descriptive only: P(win), mean place, mean peak, placement bonus
`10 x (N + 1 - place)`, bad actions, fallbacks, guard firings, decision latency. A higher variance or a larger occasional peak is not
a reason to prefer a variant.

## Bots

* Control C: `cand:m1_potodds`. References: `snap:potodds_minraise-f0a2959cd5b1` (the M0 snapshot) and `cand:rbb`.
* 16 variants, ONE conceptual factor each (override syntax `?NAME=VALUE`):
  * margin required before calling (control 0.05): `MARGIN=0.0`, `0.025`, `0.1`, `0.15`
  * Monte Carlo budget (control 300 / 300 trials): `TRIALS_PRE=100,TRIALS_POST=100`, `TRIALS_PRE=1000,TRIALS_POST=1000`, `EXACT_RIVER=True`
  * minimum-raise logic (control: always min-raise when nobody has bet more than the big blind): `MINRAISE=False` (the original non-min-raise
    policy), `MINRAISE_EQ=0.4`, `MINRAISE_EQ=0.5` (min-raise only with that equity)
  * short-stack aggression (control: none): `SHORT_BB=12.0,SHORT_EQ=0.0` (at or below 12 big blinds, open by shoving instead of min-raising),
    `SHORT_BB=12.0,SHORT_EQ=0.4` (shove only with 40% equity, else do not open), `SHORT_BB=25.0,SHORT_EQ=0.4`
  * assumed opponent range (control: uniformly random hands): `RANGE_PCT=30.0`, `50.0`, `70.0` (opponents who put in more than the big blind
    this round hold a hand from the top 30/50/70 percent by Chen rank)
* No other parameter is varied. Combinations are NOT screened; at most one combination is built after stage 2, under rule R4.

## Fields and seeds

`EX13` (12 example bots + subject), `DUP28`, `COMPETENT13_M1` (the M0 COMPETENT13 roster with the two M0 equity bots replaced by their
decision-identical twins for speed). Development block `m1dev` (seeds derive from `field/m1dev/k`; the M0 block was `m0dev`, so the seeds are
fresh). Held-out confirmation blocks are `confirmc` (EX13), `confirmd` (DUP28), `confirme` (COMPETENT13_M1), registered with `register`/`confirm`
(which seal the block until analysed, pin bot content and field identity, and run once).

## Stages and rules (fixed now)

* **Stage 1, screen.** Seeds 0..599 of `m1dev`, every bot above, all three fields (`.\run.ps1 experiment m1_screen`). Health gates first: any
  bad action, fallback, guard firing or load error in a variant disqualifies that variant from advancing until explained.
  **R1:** a variant advances if its paired score difference to C has unadjusted two-sided p < 0.10 in at least one field. (A deliberately
  generous screen; false positives are removed by stage 2. Stage-1 numbers are never used as evidence.)
* **Stage 2, replication on fresh seeds.** Each advancing variant, C, the M0 snapshot and rbb are extended to seeds 600..2599 of `m1dev`
  (2000 NEW seeds per field). **Only seeds 600..2599 are analysed in stage 2**, so selection on seeds 0..599 cannot bias it.
  **R2:** within each field, Holm-adjust the p-values of the advancing variants (family = number advancing); familywise alpha 0.05.
  **R3:** a variant is *dev-supported* if its adjusted p < 0.05 with a POSITIVE difference in at least 2 of 3 fields and it is not significantly
  negative (unadjusted p < 0.05) in the third.
* **R4 (final candidate F).** If no variant is dev-supported, F = C and nothing is confirmed. Otherwise F = the dev-supported variant with the
  largest mean paired improvement across the three fields; if two dev-supported variants belong to DIFFERENT factors, the combination of the
  two best (one per factor) is built as a second candidate F2 and enters confirmation too. No other candidate is ever confirmed.
* **Stage 3, held-out confirmation.** For each of F (and F2) and each field: `register` then `confirm` of F vs C, 2000 seeds, block
  `confirmc`/`confirmd`/`confirme`, two-sided alpha = 0.05 / 3 = 0.0167 per field (Bonferroni over the three fields; F2 would use 0.0167 / 2).
  Also register F vs `cand:rbb` per field as a secondary (descriptive) comparison.
  **R5: F improves on C only if** its confirmed difference to C is positive and significant at the registered alpha in at least 2 of 3
  fields and not significantly negative in the third. Otherwise the control is retained.
* Runtime gate for any candidate to be called viable: zero guard firings and zero fallbacks in normal runs, p99 decision latency < 100 ms,
  max < 250 ms (local, one tournament process; the container may differ).

## What this plan cannot show

The opponents are the bundled examples and the harness's own candidates, not the real weekly field. Local latency is not container
latency. Variants that matter only against smarter opponents (for example opponent-range modelling) can look neutral here.
