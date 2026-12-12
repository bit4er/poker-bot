# Mission 7 - ADDENDUM A6: replication plan for arm A2 (written 2026-11-02 ~05:10 local, BEFORE any m7s7 result has been looked at)

Fixes in advance what happens after the larger test of addendum A5 (block m7s7), so the replication cannot be shaped by its outcome.

## Trigger
Only if rules C1, C2 and C3 of addendum A5 ALL hold on block m7s7. Otherwise A2 is dropped, nothing is replicated, and W stays the recommendation.

## Replication (fresh block `m7c1`, never used; same bot file ovn9 sha256 bebf1370...1036, same arm A2, same control)
Identical layout and identical rules C1-C3, evaluated on m7c1 ALONE: COMPETENT13_M1 2500, ADV_COMP13 2500, EX13 1000, SMALLN6 1000, MIRROR_MIX13 400, ADV_TIGHT13 400.
"A2 REPLICATES" iff C1-C3 all hold on m7c1 AND, over the two blocks pooled (pair-weighted mean difference per field), COMPETENT13_M1 and ADV_COMP13 both have a
positive pooled diff and the pooled Stouffer z of those two fields is >= +3.0, and no field's pooled z is <= -1.96.
Outcome wording: C1-C3 on m7s7 only = "STAGE-2 BETTER"; plus REPLICATES = "validated on the local populations (still needs port, parity, container smoke test for deployment)";
a failed replication = "not validated"; W stays.

## After a successful replication (deployment readiness, no strategy change)
Standalone port `mission7/candidates/w_mbadapt/myAI.py` from `mission7/make_port_mbadapt.py` (frozen W untouched), decision-for-decision parity against the research arm
(identical scores on >= 300 paired tournaments in COMPETENT13_M1 and ADV_COMP13 and 0 bad actions), then the Mission 6 Linux container workflow on a branch of the private
validation repo (needs the user to supply logs: no API credentials here). Replacement of W is the USER's decision; this mission only recommends.

## What this does not show
Opponents are the development library; the real field is unknown.
