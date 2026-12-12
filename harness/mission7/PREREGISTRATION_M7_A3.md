# Mission 7 - ADDENDUM A3: the MINBET correctness family (written 2026-11-02 ~00:45 local, BEFORE any ovn8 row exists)

Adds arms to `PREREGISTRATION_M7.md`. The gate differs from the tight-field families in ONE place (S3 -> P3), because this hypothesis is not about
ADV_TIGHT13; the other gates and all later rules (stage 2, replication, replacement) are unchanged.

## Origin (disclosure, evidence level: read-only code review + exploratory counts on block m7diag logs)
* A read-only reviewer agent found that W's unopened-pot test `cur <= big_blind` (myAI.py:285) also matches a POSTFLOP bet of exactly one big blind
  (the minimum bet) or less (a short all-in), because the engine resets the current bet to 0 each street. W then min-raises with any hand and never prices
  the bet. Verified by hand-built states: 7h2c on As Kd Qh, pot 22, opponent bets 2 -> W raises; the same spot with a bet of 3 -> W folds.
* How often it happens, W logs on m7diag (150 tournaments per field): COMPETENT13_M1 6.5 spots/tournament, ADV_COMP13 8.8, EX13 0.9, SMALLN6 1.1,
  ADV_TIGHT13 0.1, SYN_POTBET13 0.1. In COMPETENT13_M1 / ADV_COMP13 the mean hand result of those spots is -3.8 / -5.1 BB when W's equity is < 0.3 and
  -0.9 / -2.1 BB at 0.3-0.5 (positive, +8.5 / +6.7 BB, at >= 0.5); in EX13 and SMALLN6 W's raises there are profitable in every band (about +3 BB).
  So the change can help the stronger-opponent fields and could hurt where the opponents' min-bets are weak bluffs. That is the question.
* The re-raise-margin concern of the same review is DROPPED: in the logs W folds 48-56% of postflop re-raise spots in the tight/pot-bettor fields and its calls
  earn +13.8 / +21.6 BB per spot, so it is not a leak.

## Control and arms (`bots/ovn8_potodds.py`, from `mission7/make_ovn8.py`, parent ovn7 dd1d7454...; with MINBET_PRICED False it must equal ovn4 W decision for
## decision: parity run on block `m7par3` first)
* Control W: `cand:ovn8_potodds?VALUE_EQ=0.7`
* U1: `cand:ovn8_potodds?VALUE_EQ=0.7,MINBET_PRICED=True` (priced like any bet: value raise at equity >= 0.7, else call iff equity >= pot odds + 0.15, else fold)
* U2: `cand:ovn8_potodds?VALUE_EQ=0.7,MINBET_PRICED=True,MINBET_MARGIN=0.05` (same, call margin 0.05 for these small bets)
No other arm. If both advance, the one with the higher pooled screen z goes to stage 2.

## Stage-1 layout (fresh block `m7s4`, seeds 0..N-1, exploratory)
COMPETENT13_M1 600, ADV_COMP13 600, EX13 600, SMALLN6 600, ADV_TIGHT13 300 pairs.
An arm ADVANCES iff ALL hold:
 P1. Pooled Stouffer z over the five fields (sum z / sqrt(5)) >= +1.0.
 P2. No field has z <= -1.0.
 P3. At least one of COMPETENT13_M1 / ADV_COMP13 has diff >= +15 AND z >= +1.0 (the fields where the defect fires).
 P4. Health clean.
Stage 2 for an advancing arm: block `m7s5`, the Mission-3-C layout of the base preregistration (rules B1-B3 apply EXCEPT that B1, the ADV_TIGHT13 gain,
is replaced by B1': COMPETENT13_M1 or ADV_COMP13 diff > 0 with one-sided z >= 1.645 and diff >= +20; B2 non-inferiority on the other fields and B3 health unchanged).

## What this does not show
A screen is never evidence. Opponents are the development library. The effect, if any, is limited to postflop spots with 0 < bet <= big blind.
