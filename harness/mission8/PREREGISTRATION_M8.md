# Mission 8 preregistration (written 2026-11-02, ledger event `m8_prereg` carries its sha256, BEFORE any row of block m8v1)

## What was decided before this, and why
1. Per-opponent adaptation (`ovn11 PER_OPP`) was investigated with a diagnostic of W's own logged re-raises (block m8diag, exploratory, W behaviour, new engine b0500a2,
   `mission8/raw_diag_analysis.txt`, `raw_diag_hetero.txt`). Result: bettors' fold-to-re-raise rates are NOT more dispersed than binomial noise (variance ratio 0.12 / 0.36 / 0.90),
   the per-opponent rule and the global A2 rule disagree on only 4.8-8.1 % of identified events (about one decision per tournament), and the per-opponent estimate predicted
   worse than the global one in MIRROR_MIX13. Expected gain over A2 is of the order of one or two score points against a paired SD of about 450: not measurable here.
   DECISION: the per-opponent direction is stopped without a screen. It is NOT claimed to be useless in a real field with more varied opponents; it is untested for effect.
2. The remaining time goes to validating the Mission 7 candidate further, on the engine that the deployed template actually uses.

## Test (confirmatory, fresh block `m8v1`, seeds 0..N-1, NEW engine b0500a2 via mission8/config_ids.json, env 64b12583c9ad)
* Control: the FROZEN W file, `file:C:/Users/ASUS/Pokerbot/harness/overnight/candidate_next/myAI.py` (sha256 9bc52558...7a92).
* Arm: the FROZEN Mission 7 candidate file, `file:C:/Users/ASUS/Pokerbot/harness/mission7/candidates/w_mbadapt/myAI.py` (sha256 33cb80e3...19bb).
* Pairs: COMPETENT13_M1 1500, ADV_COMP13 1000, MIRROR_MIX13 200, EX13 1000, SMALLN6 1000, ADV_TIGHT13 300. Run order as listed, one experiment, 4 workers.
* EX13 and SMALLN6 contain example bots that the template changed in edge cases (parity run: 50 of 60 and 43 of 60 seeds differ between engines for the same file), so on
  this engine they are slightly different opponent populations than in Missions 1-7. They are reported as such.

## Rules (identical in form to PREREGISTRATION_M7_A5.md C1-C3; all must hold for "VALIDATED ON THE NEW ENGINE")
 C1. Both COMPETENT13_M1 and ADV_COMP13 have diff (arm - W) > 0, AND their Stouffer z (z1 + z2)/sqrt(2) >= +2.33 (one-sided 1 %).
 C2. Non-inferiority on the other four fields (MIRROR_MIX13, EX13, SMALLN6, ADV_TIGHT13): no field z <= -1.96, AND the Stouffer Z over those four >= -0.5.
 C3. Health clean in every field (no bad action, fallback, load error, virtual timeout).
Failing C1 = "gain not reproduced on the new engine" (reported as such, W vs candidate recommendation reconsidered); failing C2 = regression found (reported, recommend W);
nothing is re-tuned afterwards. z = paired mean difference / SE, from `run.ps1 compare`-style paired scores (own script, same arithmetic as mission7/eval_stage2.py).

## What this does not show
Opponents are still the development library. This is local simulation on Windows, not a container test. It does not replace the Linux run of the pushed branch.
