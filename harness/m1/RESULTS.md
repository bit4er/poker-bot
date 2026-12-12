# M1 results (2026-10-24/25)

Nothing outside `C:\Users\ASUS\Pokerbot\harness\` was changed. `myAI.py`, the engine repo (HEAD 63af874) and `C:\Users\ASUS\.git` are untouched.
All numbers below come from files in this folder; the ledger (`ledger.jsonl`) records every run, registration and decision.

## 1. The candidate: `bots/m1_potodds.py`

One file, standard library plus `poker.action` / `poker.card` only, its own hand evaluator, bounded Monte Carlo equity with a private
string-seeded `random.Random`, a monotonic-clock budget per decision (`BUDGET_S`, counted in `_guard_fired`, never silent), exceptions
counted in `_fallbacks`. Default settings reproduce the M0 `potodds_minraise` policy decision for decision. Strategy switches (all off by
default): `EXACT_RIVER`, `SHORT_BB`/`SHORT_EQ`, `RANGE_PCT`; one-factor variants are built with `cand:m1_potodds?NAME=VALUE`.

## 2. Evaluator correctness (`reports/m1_evaluator_verification.txt`, 61 checks, 0 failed)

* Decoded score tuple identical to `poker.internals.hand.evaluate` on every 5-card hand (2,598,960), 1,000,000 random 7-card hands, 200,000
  6-card, 20,000 8- and 9-card, and 828,611 hands from restricted rank/suit pools (rare categories common): 4,647,571 hands, 0 mismatches.
  All 9 categories seen at least 5,000 times (an earlier 10,000 bar was a miscalibrated guess: four of a kind reached 6,513), royal flushes 928,
  steel wheels 4,940, wheel straights 9,754.
* 28 hand-written pathological cases whose expected tuples come from poker rules (both evaluators equal the expectation) and 10 named ordering/tie cases.
* 500,000 random pairs (13,263 exact ties): comparison sign identical; the tuple-to-int map over 4,773 distinct scores is strictly increasing.
* `score_checked` rejects duplicates, too few cards, out-of-range, float, bool, string and None. (The engine's evaluator does not reject a duplicate.)
* Loaded as module `myAI`, unregistered, exactly like `sandbox.py:347-350`: imports only `random`, `time`, `poker.action`, `poker.card`.
* Speed: 3.70 us per 7-card hand against 26.5 us (7.2x). Import 0.2 s including tracemalloc, 490 KiB allocated; a decision process stays at 30-55 MiB.

## 3. Behavioural parity with M0 `potodds_minraise` (`reports/m1_parity.txt`, 27 checks, 0 failed)

3,000 push-test states and 3,990 decisions in 40 real tournaments: identical Action every time and a bit-for-bit identical equity estimate.
The M0 snapshot and the M1 control scored identically on all 1,800 screening tournaments. `MINRAISE=False` equals M0 `potodds` (3,000 states).
Same decisions under PYTHONHASHSEED 0/1/4242. Decision latency p99 8.5 ms against 38.7 ms for M0. One test mistake found and fixed (the exact-river
check ignored the 3,000-trial cap) and one real wart fixed (the equity memo key now includes `RANGE_PCT`).

## 4. Ablations (plan fixed in `m1/PREREGISTRATION.md` before any variant was played; hash in the ledger)

Control C = `cand:m1_potodds`. Primary metric: mean tournament score, paired by seed. Seeds: development block `m1dev`, held-out blocks `confirmc/d/e`.

* Stage 1, screen, 600 seeds x 3 fields x 19 bots (exploratory, never used as evidence): 10 of 16 variants advanced (`reports/m1_stage1_analysis.txt`).
* Stage 2, replication on 2,000 NEW seeds per field, Holm-adjusted over the 10 advancing variants (`reports/m1_stage2_analysis.txt`). Paired difference to C, mean score:

| variant | 13-entrant examples | 28 entrants | COMPETENT13_M1 | verdict (rule R3) |
|---|---|---|---|---|
| MARGIN=0.0 | -86 | -30 | -49 | worse |
| MARGIN=0.025 | -40 | -17 | -33 | worse |
| MARGIN=0.1 | +70 | +225 | +54 | supported |
| **MARGIN=0.15** | **+121** | **+244** | **+48** | **supported (F)** |
| MINRAISE=False (the original non-min-raise policy) | -109 | -159 | -86 | significantly worse in all three fields |
| MINRAISE_EQ=0.4 | +84 | +63 | +120 | supported |
| MINRAISE_EQ=0.5 | +48 | +114 | +115 | not supported |
| RANGE_PCT=30 | +96 | +223 | +64 | supported |
| RANGE_PCT=50 | +93 | +152 | +58 | not supported: one guard firing (max decision 201 ms) in DUP28 |
| RANGE_PCT=70 | +69 | +77 | +11 | not supported |

  Not advanced, so not replicated: EXACT_RIVER (no effect, within 5 points), TRIALS 100 and 1000, the three SHORT_BB variants (small, inside the noise).
* Rule R4: F = MARGIN=0.15 (largest mean improvement, +137.6 over the fields); F2 = MARGIN=0.15 + RANGE_PCT=30 (best of the two other factors).
  Recorded in the ledger (`m1_stage2_decision`) before the 12 held-out windows were registered.

## 5. Held-out confirmation (`reports/m1_confirm_run.log`; each window registered, run once, analysed once)

2,000 pairs per window, alpha 0.05/3 = 0.0167 per field for F and 0.0083 for F2.

| comparison | field | A - B (score) | p | peak | place | P(win) | verdict |
|---|---|---|---|---|---|---|---|
| **F vs C** | 13-entrant examples | **+64.7** | 0.0075 | +57 | 4.55 vs 5.27 | 24.7% vs 22.5% | significant |
| **F vs C** | 28 entrants | **+142.8** | 0.0031 | +127 | 9.45 vs 11.02 | 16.1% vs 13.7% | significant |
| **F vs C** | COMPETENT13_M1 | **+70.9** | 0.0036 | +62 | 5.21 vs 6.08 | 20.7% vs 19.4% | significant |
| F2 vs C | 13-entrant examples | +151.5 | <0.0001 | +139 | 4.04 vs 5.34 | 26.8% vs 22.3% | significant |
| F2 vs C | 28 entrants | +127.1 | 0.0176 | +101 | 8.38 vs 10.96 | 14.8% vs 13.5% | NOT significant at 0.0083 |
| F2 vs C | COMPETENT13_M1 | -2.2 | 0.93 | -14 | 4.94 vs 6.15 | 17.4% vs 18.8% | no effect |

* Rule R5: **F improves on C**: significantly positive in 3 of 3 fields. **F2 does not** (1 of 3). F improves BOTH components: higher peak chips and a better
  finishing place, and a higher win rate (not individually tested): it is not a variance effect.
* Secondary, descriptive only (alpha 0.05, not used for adoption): F beats the `rbb` clone by +169 (examples), +336 (28 entrants), +290 (COMPETENT13_M1), all p<0.0001,
  with higher P(win) (+4.8, +4.5, +8.0 points) and much higher peak, but a WORSE mean finishing place than rbb in the two example-based fields (4.56 vs 3.30; 9.12 vs 6.13):
  rbb finishes steadily, F wins big stacks more often. F2 vs rbb: +228, +298, +285.
* Runtime gates on the held-out rows (`reports/m1_runtime_gates.txt`): F, 4,000 tournaments per field: 0 bad actions, 0 fallbacks, 0 guard firings, 0 virtual timeouts;
  p99 decision latency 8.3-8.6 ms, maximum 34.9-38.0 ms (four worker processes in parallel on a laptop).

## 6. Recovery from the memory kills (what changed, why)

Two background runs were stopped by the host's memory-pressure policy while the machine's other programs held most of its RAM (the browser alone about 5-6 GB).
This workload was small: 50-54 MiB per process, available memory never below 2.8 GB. The code did have real weaknesses, now fixed in `hx/`: every resume and
comparison loaded a whole result file as Python objects (3.1-3.4x the JSON size, about 1 GB at the 190 MB `DUP28` file), per job and per comparison.
Now: streaming reads, compact rows, one writer per result file (lock), batches of 50 with `batch_start`/`batch_commit` records and line fingerprints
(`results/*.batches.jsonl`), re-verification of every stored row on resume (seed, roster, completeness, score formula), replay-and-compare of rows from a batch that never
committed, a safe stop with exit code 3 when available memory falls below 1,000 MiB, `run_abandoned` notes for killed runs, a read-only `audit` command, and
`--fields`/`--batch-size` options. 60 of 60 stored seeds replayed in a single process matched the stored rows exactly (written by 10 workers, by the killed run, and M0).
Stage 2 finished with 1 worker for `DUP28` and 4 workers (172 MB total measured for 3) for `COMPETENT13_M1`.

## 7. What this does not show

* The opponents are the 12 bundled examples and the harness's own candidates. The real weekly field is unknown and probably stronger.
* Latency is a laptop number. The container's 1 CPU / 512 MB / 1 s limits, Docker start-up and JSON transfer were NOT reproduced: no Docker, Podman, WSL or `gh`
  exists here, and a Codespace would need a push to a remote. **No sandbox run has been done; do not claim sandbox readiness.**
* F was chosen among 10 replicated variants and then confirmed on fresh seeds; the confirmation alpha accounts for the three fields, not for the earlier selection
  (which the fresh-seed replication and confirmation are designed to absorb).
* A margin of 0.15 was the largest tested. The trend (0.0 < 0.025 < 0.05 < 0.1 < 0.15) says a higher margin may help further; nothing here says where it stops.
