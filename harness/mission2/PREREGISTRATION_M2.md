# Mission 2 (M2) - pre-registration (written 2026-10-28 before ANY M2 tournament row on blocks confirml..confirmp, m2dev, m2s2)

Its SHA-256 is written to `ledger.jsonl` (event `m2_plan`) before the first registered or screening run. Nothing here is edited afterwards; deviations are logged as deviations.

## Fixed starting point (verified at mission start 2026-10-28 01:16 UTC)
F = `submission_candidate/myAI.py` sha256 `de1fec88...0a62`. W = `overnight/candidate_next/myAI.py` sha256 `9bc52558...a687a92`. Official `poker-bot/myAI.py` prefix `7B97AAFB7B3BD37C`, poker-bot HEAD `63af874`. Mission 1 (O1) confirmed W>F on EX13/DUP28/COMPETENT13_M1 (independently recomputed by Agent B: +254.8/+519.3/+267.1, Stouffer Z 22.5). W is the **leading research candidate and the control** for new arms; F is the frozen incumbent.

## Programme M2-A: fresh W-vs-F confirmation on populations never used for W-vs-F (the claim that matters for the real field)
Question: does the W-minus-F advantage hold on unseen opponent populations, a large field, a small field, and does it stay non-inferior against tight/folding archetypes?
Subjects are the **deployable standalone files** (this also re-tests the port): subject `file:C:/Users/ASUS/Pokerbot/harness/overnight/candidate_next/myAI.py` (W) vs baseline `file:C:/Users/ASUS/Pokerbot/harness/submission_candidate/myAI.py` (F). Paired by seed and seat. Registered with `register` and run once with `confirm` (alpha 0.025 each, fixed sample sizes, no optional stopping):

| field | block | pairs | role |
|---|---|---:|---|
| DUP50 (50 entrants, 7 tables) | confirml | 600 | P1 |
| MIRROR_MIX13 (12 equity-bot proxies, margins .15/.25/.05) | confirmn | 600 | P1 |
| SMALLN6 (6 entrants) | confirmo | 1000 | P1 |
| ADV_COMP13 (tougher config-only mix) | confirmp | 1000 | P1 |
| ADV_TIGHT13 (4 nits, 4 over-folders, 4 pot-bettors) | confirmm | 2000 | P2 |

Blocks `confirml..confirmp` have never been used (no result file carries them at registration time).
* **P1 (superiority on unseen fields):** equal-weight Stouffer Z = sum(z_field)/sqrt(4) of paired W-F over DUP50, MIRROR_MIX13, SMALLN6, ADV_COMP13, one-sided, reject at Z >= 1.96 (Bonferroni across P1 and P2, overall one-sided alpha 0.05). The claim "W better than F against unseen fields" is made only if P1 holds AND at least 3 of the 4 field means are positive.
* **P2 (non-inferiority on the known weak spot):** on ADV_TIGHT13 the one-sided lower bound (mean - 1.96*SE) of W-F must exceed -60 score points. Failure means W gives up more than 60 points to tight/folding fields: reported as a trade-off, not hidden.
* Everything else (per-field p, CIs, P(win), mean place, peak, tail shares, latency) is descriptive. Health gates: 0 fallbacks, 0 guard firings, 0 bad actions, p99 decision latency < 20 ms, max < 250 ms, 0 missing/duplicate pairs, seeds equal to sha256(field/block/k).
* Interpretation rules fixed now: if P1 fails or W loses on two or more of the four fields, W stays "best known on development fields" but the claim is downgraded to "gain depends on loose-calling opponents" and the recommendation is conditional. If P2 fails the report presents F-vs-W as a trade-off.
* Stated expectation: P1 holds (W gains in every field where opponents ever call a value bet); SMALLN6 and MIRROR_MIX13 are the most uncertain; ADV_TIGHT13 is expected to be slightly negative (about -30), inside the margin.

## Programme M2-B: three single-factor refinements of W (control W)
Control = `cand:ovn3_potodds?VALUE_EQ=0.7` (decision-for-decision equal to the W research bot; `mission2/verify_ovn3_parity.py` proves default ovn3 == ovn2 on 30,000 states and the arms' differences are confined to their own spots).
Arms (labels, specs):
* A1 `cand:ovn3_potodds?VALUE_EQ=0.7,MARGIN=0.2`: margin 0.20 on W (independent replication of the only O2 arm with prior evidence; mechanism: fewer early stack-off busts, W converts survivors into wins more often than F did).
* A2 `cand:ovn3_potodds?VALUE_EQ=0.7,VALUE_FRAC=1.0,VALUE2_EQ=0.85,VALUE2_FRAC=1.5`: pot-size value bet plus a 1.5x-pot tier at equity >= 0.85 (sizing is the only monotone knob seen; low paired SD).
* A3 `cand:ovn3_potodds?VALUE_EQ=0.7,PENDING_W=0.5`: in the facing-a-bet call test, players who have not yet matched the bet and still hold chips (they act after us) count 0.5 each as random-hand opponents, preflop only (mechanism: AA is folded to a shove with three players pending behind; verified in W's own equity).
No other arm, no combination, no later-added arm.

**Stage M2-B1 screen** (exploratory, never evidence): block `m2dev` (never used), EX13 seeds 0..1199, COMPETENT13_M1 seeds 0..1199, all 3 arms + control. Pooled screen Z = (z_EX13 + z_COMP)/sqrt(2) of arm minus control. An arm advances iff pooled Z >= 1.0, neither field z < -1.0, and health is clean (no bad action, fallback, load error, virtual timeout; a guard firing counts only if the arm's slowest decision reached 250 ms). At most the 2 arms with the largest pooled Z advance. None advances -> W stays the leading candidate and M2-B ends.
**Stage M2-B2 stage 2** (fresh seeds): control + advancing arms on block `m2s2`: EX13 3000 pairs, COMPETENT13_M1 2000, DUP28 1500 (seeds k from 0; none of these seeds was run before). An arm is *stage-2 better* iff pooled Stouffer Z (3 fields) >= z(1 - 0.05/K) (K=1: 1.645, K=2: 1.960), positive mean in >= 2 of 3 fields, no field z < -1.96, clean health, AND the mean of the three field-mean differences is >= +10 (a smaller gain is reported as "no practical change"). Only the stage-2-better arm with the largest Z can be taken forward (ties: smaller change).
**Stage M2-B3 confirmation** (optional; run only if at least 75 minutes remain before 08:15 UTC when stage 2 ends): one-shot registered windows, research bots (`cand:` arm vs `cand:` control), alpha 0.05: EX13 `confirmq` 4000 pairs, COMPETENT13_M1 `confirmr` 3000, DUP28 `confirms` 2000. Adopt as "confirmed refinement of W (experimental, no port, no sandbox test)" iff pooled Z >= 1.645, >= 2 of 3 fields positive, no field significantly negative (two-sided p < 0.05), clean health, AND on the guard fields (block `m2guard`: ADV_TIGHT13 600 pairs, SYN_MANIAC13 600, MIRROR_MIX13 300; descriptive) the arm minus control is >= -40 on each. Otherwise it is reported "stage-2 better, NOT confirmed" or "not better".
A confirmed refinement would still need a standalone port, its own verification and a sandbox test; it is never silently put in place of W or F.

## Resources and order
One resource-intensive run at a time. A one-worker smoke (`m2_smoke`, block m2smoke, never evidence) exercises every new field and measures memory first; then 6 workers (the O1/O2 runs measured about 50 MiB per worker; `memguard` stops a run cleanly at < 1000 MiB available, exit code 3; I fall back to 3 then 1 worker if available memory is < 3 GB at launch). Order: M2-A (register all five, confirm one by one) -> M2-B1 -> M2-B2 -> optional M2-B3 -> independent verification -> report. The harness code, bots and config are frozen from the first `register` to the last M2-A `confirm`; screening experiments are added to `config.json` only after that.

## Time limits (UTC; mission start 01:16, session end target 09:16, report must be written by 08:45)
Setup by 02:15; M2-A by 03:45; M2-B1 by 04:45; M2-B2 by 06:15; M2-B3 (optional) by 07:45; independent verification by 08:15. An interrupted experiment keeps its completed batches; a stage that cannot finish is reported as incomplete, never replaced by a smaller one after seeing data.

## Independent verification
A separate stdlib-only script (`mission2/verify_m2.py`, written by an agent that does not import `hx/` or `analysis/`) recomputes each reported contrast from the raw jsonl rows, checks pairing, completeness, seed derivation and block disjointness, and the ledger ordering (register before first row). The statistical auditor reviews M2-A before any claim is made.

## What this does not show
Opponents are bundled examples, harness bots and synthetic archetypes, not the real field; local latency is not container latency; no run in the genuine Docker sandbox exists. Screen results are never evidence. The default Windows run has no SIGALRM.
