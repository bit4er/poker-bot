# Mission 3 (M3) - pre-registration (written 2026-10-28 ~06:00 UTC before ANY M3 tournament row on blocks m3rate, m3dev, m3s2, confirmt..confirmv)

Its SHA-256 is written to `ledger.jsonl` (event `m3_plan`) before the first M3 run. Nothing here is edited afterwards; deviations are logged as deviations.

## State at the start of M3 (all verified, see ledger)
* M2-A (five registered W-port vs F-port windows) is complete and independently recomputed (`mission2/verify_m2a_output.txt`): P1 holds (Stouffer Z 11.32, 4/4 fields positive: DUP50 +764, MIRROR_MIX13 +126, SMALLN6 +127, ADV_COMP13 +51); **P2 fails** (ADV_TIGHT13 W-F = -58.9, SE 17.1, lower bound -92.4 < -60): W gives up about 59 points to a field of nits, over-folders and pot-bettors. Reported as a trade-off.
* M2-B1 screen: A1/A2/A3 none advanced; M2-B ended. W stays the leading candidate and the control; F stays the frozen baseline.
* W = `overnight/candidate_next/myAI.py` sha256 `9bc52558405b249c7791f2af15176414598f945305ace757333a57a1dd687a92`; F = `submission_candidate/myAI.py` sha256 `de1fec881c47aea702ec485ffe62852039a2bef35895363a4599419a303c0a62`. Neither is touched.

## Programme M3-A: strategist-panel hypotheses (control W)
Source: read-only strategist panel + skeptic (workflow wf_40914bdd-633, `mission2/research/m3_hypotheses.json`). Candidate file `bots/ovn4_potodds.py` (parent `bots/ovn3_potodds.py` sha256 8f83aa4e...; defaults bit-identical to the parent, `mission3/verify_ovn4_parity.py`). Control = `cand:ovn4_potodds?VALUE_EQ=0.7` (= W research bot; = ovn3 default on 30,000 states).
Arms (labels and specs), each a single switch group added to the control:
* FBR78 `RERAISE_EQ=0.78,RERAISE_POST_ONLY=True` - postflop facing a bet with equity >= 0.78: raise to cur + max(min_raise, int(0.75 * (pot + pay))) instead of calling.
* FBJAM `RERAISE_EQ=0.70,RERAISE_POST_ONLY=True,RERAISE_JAM_SPR=1.0` - same at 0.70, and shove when our remaining stack <= 1.0 x (pot + pay).
* S2 `SHOVE_MARGIN=0.05` - preflop facing an all-in, nobody left to act, bet <= 8 BB and call costs <= 30% of our stack: call margin 0.05 instead of 0.15.
* POS50 `OPEN_PCT=50,OPEN_K=4` and POS35 `OPEN_PCT=35,OPEN_K=4` - unopened preflop, not a blind, >= 4 live opponents yet to act: open only the top 50% (35%) of hands by Chen percentile; otherwise check/fold.
* RELPRE `MINRAISE_REL=1.0,MINRAISE_REL_PRE_ONLY=True` - the existing equity-relative open gate restricted to preflop (diagnostic control for POS).
No other arm, no combination, no later-added arm. (H-SQZ2, H-BB3, range-narrowing, VALUE_EQ-by-n and the S1 refund fix were dropped by the skeptic and are not tested; S1 is a correctness note only.)

**Fire-rate check** (mechanism, not evidence): `analysis/ovn_firerates.py` on block `m3rate` (EX13 and COMPETENT13_M1, 100 tournaments each, one process) reports the per-tournament means of each arm's counter (reraise_post, jam, shove_margin_applied, pos_gate_blocked) and the share of tournaments in which it fired. An arm whose key counter averages < 0.3 per tournament (S2: < 0.5) is labelled "low fire rate"; a null result for such an arm is reported as **untestable at this sample size, not as a refutation**.

**Stage M3-1 screen** (exploratory, never evidence): block `m3dev` (never used), EX13 seeds 0..1199 and COMPETENT13_M1 seeds 0..1199, all six arms plus control. Pooled screen Z = (z_EX13 + z_COMP)/sqrt(2) of arm minus control. An arm advances iff pooled Z >= 1.0, neither field z < -1.0, and health is clean (no bad action, fallback, load error, virtual timeout; a guard firing counts only if the arm's slowest decision reached 250 ms). At most the 2 arms with the largest pooled Z advance. None advances -> W stays and M3-A ends (a negative result, reported).
**Stage M3-2** (fresh seeds): control + advancing arms on block `m3s2`: EX13 3000 pairs, COMPETENT13_M1 2000, DUP28 1500, plus guard fields on the same block: ADV_TIGHT13 600 and MIRROR_MIX13 300 (descriptive; ADV_TIGHT13 diff < -40 or MIRROR_MIX13 diff < -40 is reported as a harm flag). An arm is *stage-2 better* iff pooled Stouffer Z over the three main fields >= z(1 - 0.05/K) (K=1: 1.645, K=2: 1.960), positive mean in >= 2 of 3 fields, no field z < -1.96, clean health, AND the mean of the three field-mean differences is >= +10 (smaller = "no practical change"). Only the stage-2-better arm with the largest Z goes forward (ties: the smaller change).
**Stage M3-3 confirmation** (only if >= 90 minutes remain before 11:15 UTC): one-shot registered windows, research bots (arm vs control), alpha 0.05: EX13 `confirmt` 4000 pairs, COMPETENT13_M1 `confirmu` 3000, DUP28 `confirmv` 2000 (blocks never used). Adopt as "confirmed refinement of W (experimental, no standalone port, no sandbox test)" iff pooled Z >= 1.645, >= 2 of 3 fields positive, no field significantly negative (two-sided p < 0.05), clean health, AND the ADV_TIGHT13/MIRROR_MIX13 guard differences (block `m3guard`, 600 / 300 pairs, descriptive) are each >= -40. Otherwise "stage-2 better, NOT confirmed" or "not better". A confirmed refinement still needs a standalone port, its own verification and a sandbox test and is never silently put in place of W or F.

## Resources and order
One resource-intensive run at a time; 4 workers (about 30 MiB each measured; machine had 7-8 GB free); `memguard` stops a run at < 1000 MiB available. Order: fire-rate check -> M3-1 -> M3-2 -> optional M3-3 -> independent recomputation (`mission2/verify_m2.py`, stdlib-only) of every reported contrast -> report. `config.json` and `bots/` are frozen from the first registration of a confirmation window.

## Time limits (UTC; mission 3 started 04:21, 8-hour window ends 12:21; report by 11:45)
M3-1 by 07:15; M3-2 by 09:15; M3-3 (optional) by 11:15; independent verification and report by 11:45.

## What this does not show
Opponents are bundled examples, harness bots and synthetic archetypes, not the real field; local latency is not container latency; there is still no genuine Docker/sandbox test of anything. Screen results are never evidence. Equity is always computed against random hands, so every gate is only as good as that approximation.
