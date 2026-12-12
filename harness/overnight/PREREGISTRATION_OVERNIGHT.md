# Overnight programme O1 - pre-registration (written 2026-10-27 before ANY tournament of block ovndev was played)

Its SHA-256 is recorded in `ledger.jsonl` (event `overnight_plan`) before the first run. Nothing in it is changed afterwards; deviations are reported as deviations.

## Question and metric
Does any single-factor change to the frozen validated policy **F** (`cand:m1_potodds?MARGIN=0.15`, id `m1_potodds+MARGIN=0.15-e168cb283890`; standalone port `submission_candidate/myAI.py`, sha256 `de1fec88...`) raise the mean tournament score `peak + 10*(N+1-place)`, paired by seed (same seed, seat, opponents)? Secondary, descriptive only: P(win), mean place, mean peak, bad actions, fallbacks, guard firings, latency. F stays the control and the deployed candidate unless an arm completes the whole pipeline below.

## Arms (13; labels in `overnight/arms.json`, exact spec spellings matter because bot ids are content hashes)
* B1 margin level (file bots/m1_potodds.py): `MARGIN=0.2`, `0.25`, `0.3`; positive control `MARGIN=0.0` (known to be much worse than F; if F minus MARGIN=0.0 does not show z > 1.96 in BOTH screen fields, the screen is declared invalid and nothing advances).
* B2 open gate (file bots/ovn_potodds.py, defaults = F decision for decision, proven by `analysis/verify_ovn.py`): `MINRAISE_EQ=0.4`, `MINRAISE_EQ=0.3`, `MINRAISE_REL=1.0` (min-raise only if equity*(live opponents+1) >= 1.0).
* B2 margin shape: `MARGIN=0.05,MARGIN_MULT=0.5` and `MARGIN=0.0,MARGIN_MULT=0.375` (call iff equity >= need*(1+MULT)+MARGIN).
* B3 value sizing: `VALUE_EQ=0.7` (postflop, first to act, equity >= 0.7 -> raise 0.75 pot instead of a min-raise) and `VALUE_EQ=0.7,RERAISE_EQ=0.85` (also re-raise 0.75 pot when facing a bet with equity >= 0.85).
* B3 short-stack margin (M = (stack+bet)/(SB+BB+seats*ante) <= 10): `MARGIN_SHORT=0.05` and `MARGIN_SHORT=0.25` (two-sided, so a direction is not assumed).
No combinations are screened. All parameters not named stay at F's values.

## Fields, blocks, seeds
EX13, DUP28, COMPETENT13_M1. Development block `ovndev` (never used before); confirmation blocks `confirmf` (EX13), `confirmg` (DUP28), `confirmh` (COMPETENT13_M1), never used before. Seeds are derived from `field/block/k`. Existing blocks m0dev, m1dev, confirmc/d/e, portdev, portpar are never reused as evidence.

## Resources
`experiment` runs with 6 workers (measured: about 50 MiB per worker process; 4-worker runs showed 5-6 GB available; `memguard` stops the run cleanly with exit code 3 if available memory falls below 1000 MiB; I re-check available memory before each launch and fall back to 4 then 2 workers if it is below 4 GB). One resource-intensive experiment at a time. Batches of 50 are committed to disk; interrupted runs resume from verified batches.

## Stage S1 - screen (exploratory, never evidence)
EX13 and COMPETENT13_M1, seeds 0..799, all 13 arms and F (`.\run.ps1 experiment ovn_screen`).
**Rule S1.** For each arm, z per field = mean paired difference / SE (arm minus F). Pooled screen Z = (z_EX13 + z_COMP)/sqrt(2). An arm advances if Z >= 1.2816 (one-sided 0.10), it is not significantly negative (z < -1.96) in either field, and it has clean health (no bad action, fallback, load error or virtual timeout; a guard firing counts only if that arm's slowest decision reached 250 ms). At most the **4** arms with the largest Z advance. If none advances, the programme ends with F retained.

## Stage S2 - replication on fresh seeds
Only the advancing arms and F: EX13 seeds 800..2799 (2000 new), DUP28 seeds 0..1999 (2000, never run in ovndev), COMPETENT13_M1 seeds 800..1799 (1000 new). Seeds 0..799 of EX13/COMPETENT13_M1 are NOT analysed in stage 2.
**Rule S2.** With K advancing arms, an arm is *stage-2 better* iff all hold: pooled Stouffer Z = (z_EX13 + z_DUP28 + z_COMP)/sqrt(3) >= z(1 - 0.05/K) (K=1: 1.645, 2: 1.960, 3: 2.128, 4: 2.241); positive mean difference in at least 2 of the 3 fields; no field with z < -1.96; clean health.
**Rule S3.** Of the stage-2-better arms, only the one with the largest Z is ever confirmed (ties: the smaller change from F). No combination of arms is built or confirmed in this programme.
**Rule S4.** If no arm is stage-2 better, F is retained and the confirmation stage is not run.

## Stage S3 - held-out confirmation (one arm, one shot)
Registered with `register` before any confirm (pins bot content, field identity and the harness code hash; the harness code is frozen from the moment of registration to the end of the last confirm; the selftest is rerun and green before registering): winner vs F, EX13 on `confirmf` (3500 pairs), DUP28 on `confirmg` (3500), COMPETENT13_M1 on `confirmh` (2500), registered alpha 0.05 per field (the decision uses the pooled rule below).
**Rule S5. The arm replaces F as the validated candidate only if all hold:** pooled Z = (z_EX13 + z_DUP28 + z_COMP)/sqrt(3) >= 1.645 (one-sided 0.05) computed from the confirm results; positive mean in at least 2 of 3 fields; no field significantly negative (two-sided p < 0.05); clean health and runtime gates (p99 decision latency < 100 ms, max < 250 ms, zero fallbacks). The M1 rule R5 (significantly positive at 0.0167 in at least 2 of 3 fields) is reported alongside, descriptively. Dev seeds are never pooled with confirmation seeds; the expected gain is quoted from the confirmation window only.
A confirmed arm is labelled "confirmed in development fields, NOT sandbox-tested". It does not overwrite `submission_candidate/myAI.py`; a separate standalone port is built in `overnight/candidate_next/` and put through the port's verification suite.

## Synthetic fields (descriptive only, separate from all claims about the real field)
SYN_STATION13, SYN_MANIAC13, SYN_NIT13, SYN_OVERFOLD13, SYN_POTBET13, SYN_MIX13 (bots/syn_*.py, 12 opponents of one archetype or a mix). After the dev decisions F and the winner (and the stage-2 arms if time permits) play 600 seeds per field on block `syndev`. Used only to attribute a gain or leak to a mechanism and to look for weaknesses; never to select or reject a candidate.

## Time limits (UTC, mission start 01:21; hard stop for writing the report 07:15)
Screen must finish by 03:45 (if behind, arms are dropped from the END of the arm list in `config.json`, never selected after seeing results); stage 2 by 05:00; confirmation by 06:20; otherwise the stage is declared incomplete and F is retained. An interrupted experiment keeps its completed batches and is reported as interrupted.

## Independent verification
After each decision, a verifier that does NOT import the harness runner or `analysis/analyze_ovn.py` recomputes every reported contrast from the raw jsonl rows with its own code (plain json, own paired statistics, own Stouffer/Holm) and checks pairing, completeness and health. Disagreement is reported and the claim is withdrawn until resolved.

## Expectation (stated in advance)
The most likely outcome is that F is on a plateau and is retained. The margin curve was already flattening between 0.10 and 0.15 in two fields, a screen of 800 seeds can only see gains of roughly +100 (EX13), and the confirmation can only confirm gains of about +45 or more. A null result is therefore not evidence that F is optimal.

## What this does not show
The opponents are the bundled examples, the harness's own bots and synthetic archetypes, not the real field; local latency is not container latency; no real sandbox run exists. Selection of one arm among 13 is protected by the fresh-seed stage 2 and the one-shot confirmation, not by the screen.
