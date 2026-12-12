# Mission 7 - ADDENDUM A4: the ADAPTIVE MIN-BET family (written 2026-11-02 ~03:50 local, BEFORE any ovn9 row exists)

Adds arms to `PREREGISTRATION_M7.md`; the gate is the same as addendum A3's (P1-P4, below), on a FRESH block, with four fields.

## Results of earlier families (recorded, not reinterpreted)
* A1 BARREL (block m7s1): B1/B2/B3 dropped (S1/S2). A2 TIGHT GATE (block m7s3): T1/T2/T3 dropped (S1/S2).
* A3 MINBET (block m7s4): U1 pooled z -1.96, min field z -3.42 (EX13); U2 pooled -1.66, min -2.87 (EX13); both DROPPED (P1, P2). Their ADV_COMP13 gains
  (+38.7 z 1.58, +58.2 z 2.55) were real-looking but EX13 (-30.4, -25.0) and SMALLN6 (-8.3, -9.5) were significantly negative. Raw: raw/screen4_*.
* A diagnostic-tool bug was found and fixed during this period (analyze_logs.hands split a hand at a same-street repeat); the harness scores behind every
  screen are unaffected; corrected re-analysis in logs/reanalysis_fixed_*.txt (NIT/OVERFOLD numbers unchanged, other fields' counts moved).

## Origin of the hypothesis H-MBADAPT (disclosure, evidence level: exploratory, from block m7diag logs, fixed segmentation, and the m7s4 screen)
* W's re-raise into a postflop min-bet (0 < cur <= big blind, with any hand) is an EXPLOIT that works where opponents fold to it and fails where they call.
  After that re-raise the hand ENDS (opponents fold) 93% of the time in EX13 and 95% in SMALLN6, but only 40% in ADV_COMP13 and 42% in COMPETENT13_M1,
  where the opponents mostly just call (58-59%); the mean hand result when called is -1.4 BB (ADV_COMP13) vs positive elsewhere.
* The spot occurs 6.4-8.6 times per tournament in COMPETENT13_M1/ADV_COMP13 (enough for W to learn from its own outcomes inside one tournament) and about
  0.9-1.1 times in EX13/SMALLN6 (so the default - exploit - stays there).
* Not shown: that learning inside a tournament is fast and accurate enough to capture the ADV_COMP13 gain without costing EX13/SMALLN6; that the observable
  generalises to other opponents. Parameters below were chosen from the m7diag look and are NOT validated by it; fixed here and not changed after any m7s6 row is seen.

## Control and arms (`bots/ovn9_potodds.py` from `mission7/make_ovn9.py`, parent ovn8 30e3e7c9...; with MINBET_ADAPT False it must equal ovn4 W decision for decision:
## parity run on block `m7par4` first)
Semantics: after each re-raise into a min-bet, the next W decision classifies it: new hand = SUCCESS (the hand ended), otherwise FAILURE. s = (successes + 0.9*3)/(re-raises + 3).
When s < 0.65 the min-bet spot is priced like any bet (ovn8 MINBET logic) for the rest of the tournament.
* Control W: `cand:ovn9_potodds?VALUE_EQ=0.7`
* A1: `cand:ovn9_potodds?VALUE_EQ=0.7,MINBET_ADAPT=True`  (priced call margin 0.15)
* A2: `cand:ovn9_potodds?VALUE_EQ=0.7,MINBET_ADAPT=True,MINBET_MARGIN=0.05`
No other arm or parameter value. If both advance, the higher pooled screen z goes to stage 2.

## Stage-1 layout (fresh block `m7s6`, seeds 0..N-1, exploratory)
COMPETENT13_M1 600, ADV_COMP13 600, EX13 600, SMALLN6 600. An arm ADVANCES iff ALL hold:
 P1. Pooled Stouffer z over the four fields (sum z / sqrt(4)) >= +1.0.
 P2. No field has z <= -1.0.
 P3. At least one of COMPETENT13_M1 / ADV_COMP13 has diff >= +15 AND z >= +1.0.
 P4. Health clean.
Stage 2 for an advancing arm: block `m7s7`, layout ADV_TIGHT13 600, EX13 1500, COMPETENT13_M1 1000, SMALLN6 1000, MIRROR_MIX13 600, ADV_COMP13 1000, DUP50 600; B1' (COMPETENT13_M1
or ADV_COMP13 diff > 0 with one-sided z >= 1.645 and diff >= +20), B2 (no other field z <= -1.96 and Stouffer over the others >= -0.5), B3 health clean. Replication on
`m7c1` as in the base preregistration.

## What this does not show
A screen is never evidence. Opponents are the development library. The adaptation is a heuristic about one spot.
