# Mission 7 - ADDENDUM A5: larger fresh-seed test of the ADAPTIVE MIN-BET arm A2 (written 2026-11-02 ~04:50 local, BEFORE any row of block m7s7)

This is a DEPARTURE from the base preregistration and is disclosed as one: arm A2 did NOT advance under addendum A4's screen (see below). It is tested again
on fresh seeds with a larger N because the screen was underpowered, with a STRICTER bar than the screen. The failed screen stays on record and counts as a
repeat attempt at the same hypothesis (alpha is not adjusted for it; the bar below is deliberately conservative to compensate).

## The failed screen (block m7s6, A4 gates, recorded not reinterpreted)
Arm minus control W, n=600 pairs per field: A1: COMPETENT13_M1 +9.8 (z 0.54), ADV_COMP13 +16.9 (z 0.75), EX13 +0.0 (0 differing pairs), SMALLN6 -0.5 (z -1.00) -> pooled z +0.15.
A2: +17.5 (z 0.97), +19.0 (z 0.93), +0.0 (0 differing pairs), -0.4 (z -1.00) -> pooled z +0.45. Both DROPPED under A4 (P1 pooled >= 1.0 fail; P2 min z > -1.0 fail
by SMALLN6 z = -1.00 on a 0.4-point difference; P3 fail: z < 1.0). Raw: raw/screen5_*. The adaptation never fired in EX13 (identical to W on every pair).
Why a retest: both competent fields have the same sign, the pairs' SD of differences is 440-500, so n=600 gives SE ~18-22 against effects of ~15-20.
Selection: A2 is chosen over A1 because it has the higher pooled screen z (A4's own tie-break rule); no other arm, parameter or field is added.

## Test (fresh block `m7s7`, seeds 0..N-1; `bots/ovn9_potodds.py` UNCHANGED, sha256 bebf1370...1036)
* Control W: `cand:ovn9_potodds?VALUE_EQ=0.7`;  Arm A2: `cand:ovn9_potodds?VALUE_EQ=0.7,MINBET_ADAPT=True,MINBET_MARGIN=0.05`.
* Pairs: COMPETENT13_M1 2500, ADV_COMP13 2500, EX13 1000, SMALLN6 1000, MIRROR_MIX13 400, ADV_TIGHT13 400. Run order as listed, one experiment.

## Rules (all must hold for "STAGE-2 BETTER"; otherwise A2 is dropped for good and W stays)
 C1. Both COMPETENT13_M1 and ADV_COMP13 have diff > 0, AND their Stouffer z (z1 + z2)/sqrt(2) >= +2.33 (one-sided 1%).
 C2. Non-inferiority on the other four fields: no field z <= -1.96, AND the Stouffer Z over those four >= -0.5.
 C3. Health clean in every field (no bad action, fallback, load error, virtual timeout).
"Stronger than W" additionally requires the replication of the base preregistration (a second fresh block with the same rules) and the replacement rule (standalone port,
parity, container smoke test). If time does not allow the replication, the result is reported as "promising, not validated".

## What this does not show
Opponents are the development library. The mechanism concerns one spot (re-raising postflop minimum bets) and is invisible in weak-opponent fields by construction.
