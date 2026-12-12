# Mission 7 - preregistered gates (written 2026-11-01 ~22:50 local, BEFORE any candidate-vs-W row exists)

Its SHA-256 goes to `ledger.jsonl` (event `m7_prereg`) before the first candidate screen. It is not edited afterwards. Arms are added as
dated ADDENDA (new sections at the end), each written and hashed before that arm's first run. A rule is never changed after its results
are seen; a deviation is logged as a deviation.

## What exists already (not an experiment of this mission)
* The diagnostic run `run_diag1.ps1` (block `m7diag`, W and D0 = ovn5 with the value raise off, 150 seeds per field, decision logs). It is
  DESCRIPTIVE: it produces hypotheses and measures nothing that decides a candidate. Block `m7diag` is never used for a decision.

## Control and comparison
* Control for every candidate: W = `bots/ovn5_potodds.py` (or its descendant ovn6) with `VALUE_EQ=0.7` and every other switch off. That is
  decision-for-decision the frozen W research bot (parity to ovn4 proven; ovn6 gets its own parity proof before use). The frozen
  standalone W (`overnight/candidate_next/myAI.py`, sha256 9bc52558...687a92) is never edited.
* Every comparison is candidate minus W, paired on identical seeds in one field, mean score difference, SE from the paired differences,
  z = diff / SE. Fields (all existing definitions in config.json, none edited): ADV_TIGHT13, COMPETENT13_M1, EX13, ADV_COMP13, SMALLN6,
  MIRROR_MIX13, DUP50, DUP28. Health (bad actions, load errors, virtual timeouts, fallbacks) must be clean in every arm.
* Seed blocks are fresh and single-purpose: `m7s1` (stage-1 screens), `m7s2` (stage-2), `m7c1`, `m7c2` (confirmation / replication). A block
  is never reused for a different decision and never reused after it has been looked at for selection.

## Stage 1 - SCREEN (exploratory; never evidence)
Per arm, block `m7s1`, seeds 0..599 in ADV_TIGHT13, COMPETENT13_M1, EX13, ADV_COMP13 (SMALLN6 added when the arm's mechanism concerns small fields).
An arm ADVANCES iff ALL hold:
 S1. Pooled (Stouffer) z over the screened fields >= +1.0.
 S2. No screened field has z <= -1.0.
 S3. ADV_TIGHT13 diff >= +15.
 S4. Health clean.
Arms that do not advance are dropped, not retuned on the same block. The result is recorded either way.

## Stage 2 - FRESH-SEED TEST (block `m7s2`, experimental, still not a one-shot confirmation)
Only advancing arms, one arm per hypothesis family, fixed before the run. ADV_TIGHT13 1500, EX13 1500, COMPETENT13_M1 1000, SMALLN6 1000,
MIRROR_MIX13 600, ADV_COMP13 1000, DUP50 600 pairs (the M3-C layout). The arm is STAGE-2 BETTER iff ALL hold:
 B1. ADV_TIGHT13: diff > 0 with one-sided z >= 1.645 AND diff >= +20.
 B2. Non-inferiority on the six other fields: no field z <= -1.96, AND the Stouffer Z over those six fields >= -0.5.
 B3. Health clean on every field.
A candidate is "stronger than W" only if it is STAGE-2 BETTER and then REPLICATES: the identical comparison on a second fresh block
(`m7c1`, same pair counts) must satisfy B1-B3 again, and the pooled estimate over the two blocks must have all fields' diffs not
significantly negative (z > -1.96 each) with ADV_TIGHT13 z >= 2.33 (one-sided 1%) on the pooled data. Anything less is reported as
"promising, not validated".

## Replacement rule (what would justify replacing W)
Stage-2 better + replicated (above) + a standalone port with decision-for-decision parity against the research bot on >= 3000 sampled
states, 0 fallbacks, p99 decision time not worse than W + 5 ms, and a Linux container smoke test (Mission 6 workflow). Until all hold,
W remains the recommendation.

## What none of this shows
Opponents are the development library and synthetic archetypes; the real field is unknown. Equity vs random hands is the only strength
measure in the bot. Local timing is not container timing. The Windows engine does not enforce the 1 s limit.
