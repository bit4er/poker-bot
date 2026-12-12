# Mission 8 - ADDENDUM A1: properly powered repeat of the new-engine test (written 2026-11-02 ~15:50, BEFORE any row of block m8v2)

## Why this exists (disclosed as a repeat)
`PREREGISTRATION_M8.md` test on block m8v1 FAILED its rule C1 (Stouffer +1.73 < 2.33; all target diffs positive: COMPETENT13_M1 +13.1 SE 10.7, ADV_COMP13 +19.5 SE 15.9,
MIRROR_MIX13 +77.1 SE 58.9; C2 and C3 held). The cause I can state is my own sizing: with 1500 and 1000 pairs the expected z at the Mission 7 effect sizes (about +24 / +26) is
about 1.8, below the gate, so the test was likely to fail even if the effect is real. That is a statement about power, not evidence that the effect is absent; it is also NOT
a license to relax the gate. The m8v1 result stays on record and counts as a first attempt: alpha is NOT adjusted for the repeat, the rules below are unchanged, and the
final report states both outcomes whatever happens now.

## Test (confirmatory, fresh block `m8v2`, NEW engine b0500a2, env 64b12583c9ad; same files as before)
* Control: frozen W file (sha256 9bc52558...7a92). Arm: frozen Mission 7 candidate file (sha256 33cb80e3...19bb). Nothing about either bot is changed.
* Pairs: COMPETENT13_M1 3000, ADV_COMP13 1200, MIRROR_MIX13 150, EX13 600, SMALLN6 600, ADV_TIGHT13 200. Run order as listed, one experiment, 4 workers.
  Expected z at the Mission 7 effects: about 3.2 and 1.8 (Stouffer about 3.5 against the gate 2.33).
* Rules C1-C3 EXACTLY as in PREREGISTRATION_M8.md, evaluated on m8v2 ALONE:
  C1 both COMPETENT13_M1 and ADV_COMP13 diff > 0 and (z1+z2)/sqrt(2) >= 2.33;  C2 no other field z <= -1.96 and the Stouffer Z over the other four >= -0.5;  C3 health clean.
* Wording of outcomes (fixed now): m8v2 passes C1-C3 -> "validated on the new engine on the second of two fresh blocks (first block failed C1 for lack of power)".
  m8v2 fails C1 -> "not validated on the new engine"; the Mission 7 evidence remains as it was; W vs candidate is then the user's call with that disclosed.
  m8v2 fails C2 -> "regression found"; recommend W.

## Time rule
If the experiment is not finished by 17:50 local, it is stopped (rows already stored are kept, never selectively used) and the report says "not completed".

## What this does not show
Same development library of opponents; local simulation, not a container test (the container test is a separate, already-passed check of loading, protocol and timing only).
