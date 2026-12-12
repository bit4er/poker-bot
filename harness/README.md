# M0 poker experiment harness

Reproducible paired-seed experiments for the Warwick AI poker competition. Lives outside the engine repo; reads it, never writes to it.
Standard library only. **This is not the competition bot**: nothing here is `myAI.py`, and nothing here reproduces earlier reported
numbers.

## Layout

| Path | What |
|---|---|
| `run.ps1`, `run.py` | launcher and CLI |
| `config.json` | paths, timeout/emulation settings, the pinned engine commit, **field definitions**, **experiment definitions** (`smoke`, `bakeoff`) |
| `hx/` | harness code: `paths` (write guard), `engine` (read-only import + fingerprint), `loader` (specs, snapshots, lint, competition-style loading), `runner` (fields, instrumentation, tournaments, results, comparisons), `stats`, `ledger`, `selftest` |
| `bots/` | experimental candidates (see below) and their shared `hxlib.py` |
| `fixtures/` | deliberately broken bots used only by the self-test |
| `snapshots/` | immutable, content-addressed copies of every bot that was run (`<name>-<sha12>/`, with `manifest.json`) |
| `results/` | one JSONL row per tournament per bot: `results/<field>__<block>.jsonl` (the `*selftest*` files are the self-test's) |
| `ledger.jsonl` | append-only log: `run_start` / `run_end` (a start without an end is an aborted run), `register`, `confirm_result`, `experiment_end` |
| `reports/` | text reports written by `experiment` |
| `selftest/` | scratch of the self-test, and `last_green.json` (hash of the code that last passed it) |
| `archive/pre-review-20261022/` | results and the smoke report from before the independent review; produced by older code, kept for the record, not comparable |
| `SOURCE_NOTES.md` | engine files and line numbers the harness relies on, and where it differs from the weekly tournament |

## Commands (PowerShell, from this folder)

```powershell
cd C:\Users\ASUS\Pokerbot\harness

.\run.ps1 selftest                  # full validation (about 80 s); must say "N/N checks passed" before trusting anything
.\run.ps1 selftest --quick          # same without the cross-process section (writes no green stamp)
.\run.ps1 experiment smoke          # the small smoke test (about 40 s)

.\run.ps1 lint cand:potodds cand:rbb            # static traps (bare except, numpy, global random, dataclass+__future__ ...)
.\run.ps1 snapshot cand:potodds "cand:potodds?MARGIN=0.1" submission

# one bot over a seed window (resumable; re-running skips stored seeds)
.\run.ps1 run --subject cand:potodds --field EX13 --block dev1 --start 0 --count 200 --workers 4

# paired comparison of two bots that were run on the same seeds (always EXPLORATORY)
.\run.ps1 compare --a cand:potodds --b cand:rbb --field EX13 --block dev1
.\run.ps1 report  --field EX13 --block dev1

# run both arms, then compare
.\run.ps1 pair --subject cand:potodds --baseline submission --field EX13 --block dev1 --count 200 --workers 4
```

Bot specs: `ex:NAME` (an engine example, loaded in place), `cand:NAME` (`bots/NAME.py`), `fixture:NAME`, `file:PATH`,
`submission` (the submission repo's `myAI.py`, read-only), `snap:ID`. Append `?NAME=VALUE,...` to override top-level constants of a
candidate in its snapshot copy, e.g. `"cand:pushfold_static?PUSH_PCT=8"` (quote it in PowerShell). The constant must be assigned
exactly once at top level; the harness verifies after loading that the override is really in effect.
Block names must be lower-case letters, digits and underscores (`dev1`, `m0dev`).

`run.ps1` runs the **engine venv's** Python (it has `pyyaml`; the Python on PATH does not) with `PYTHONHASHSEED=0 python -B -s -P`.
Do not use `-I` or `-E`: they ignore `PYTHONHASHSEED`. Nothing is installed, and the environment variables and working directory it
sets are restored when it finishes.

## Launching the full M0 bake-off (only after `selftest` is green and you have read the smoke report)

```powershell
cd C:\Users\ASUS\Pokerbot\harness
.\run.ps1 selftest                  # all checks must pass
.\run.ps1 experiment bakeoff        # 6 bots x (EX13 + DUP28) x 1000 seeds, 6 worker processes, block "m0dev"
```

Rough cost from the smoke run, serial: `potodds` about 1-2 s per tournament, `potodds_minraise` about 0.6 s, everything else under 0.1 s,
so about 1.5 CPU-hours in total, about 15-25 minutes with 6 workers. It is resumable: if interrupted, run the same command again
(never start two runs that write the same results file). Latencies recorded under 6 busy workers are inflated; for the latency gates
run one bot with `--workers 1` on an idle machine. A failure in any worker stops the run promptly.
Results are **exploratory** and are printed with intervals that are unadjusted for the number of comparisons. A ship decision needs
`register` + `confirm` on a fresh `confirm*` block (below).

## Method

* **Pairing.** A result row is one tournament for one bot in the subject seat. For a given `(field, block, k)` the tournament seed
  (`sha256("field/block/k")`, 48 bits), the opponents, their order and the subject's list index are fixed, whatever the bot is. Same
  seed means the same decks (`engine.py:89-90, 203`).
* **Pairing is verified, not assumed.** `compare` only pairs two arms that share ONE environment and ONE field identity, checks seed,
  seat index, field size and opponent order on every pair, and refuses a partial window. The environment covers the engine sources
  **including the example bots**, Python, hash seed, timeout, emulation and `--strict`; the field identity covers the field definition
  and the content hash of every opponent. Editing an opponent therefore starts a new group instead of silently mixing old and new rows.
* **Seat rotation.** The subject sits at list index `k mod n`, so over `n` consecutive seeds it visits every list position once, and
  `selftest` checks that the engine seats it at table `i mod tables`, seat `i div tables` as assumed (`tournament.py:84-91`).
* **Fields** (`config.json`): `EX13` = the 12 examples + subject; `DUP28`, `DUP50` = the subject plus 27 / 49 opponents made of whole
  copies of the 12 examples and a seeded extra draw; `COMPETENT13` = a hypothetical stronger field (defined but not yet run).
* **Score.** Read from `Tournament.standings()`. For every entrant of every tournament the harness re-derives
  `score = peak + 10 (n + 1 - place)` and checks it, checks places are `1..n`, the winner holds all `200 n` chips, and that the
  engine's bad-action count equals the harness's own classification of what each bot returned.
* **Evidence levels.** Every comparison prints `EXPLORATORY`. Fewer than 30 pairs prints `NO INFERENCE`. The Student-t interval is the
  primary one; the seeded bootstrap is a diagnostic (a simulation of score-like data showed it under-covers at n around 30), and
  disagreement means "collect more seeds". `P(win)` is reported but is a high-variance decomposition, not a proxy for score.
* **Confirmatory evidence** comes only from `register` then `confirm`:
  `register` pins the CONTENT of both bots (every file, helper modules included), the field and its opponents, the engine sources,
  the timeout/emulation settings, the harness code, the seed window and alpha, and refuses a window that is too small (< 30 pairs), not
  fresh, or not in a `confirm*` block; it needs a green selftest for the current code. `confirm` re-verifies every pin, runs exactly the
  registered window, analyses it at the registered alpha, once. Between `register` and `confirm` the block is sealed (`compare` and
  `report` refuse it). Repeat attempts at the same hypothesis are counted and warned about but **alpha is not adjusted for them**.
* **Health is shown with every comparison:** bad actions, load failures, virtual timeouts, fallbacks (`n/a` when a bot exposes no
  counter, which is not the same as zero), and the same for the opponents.
* **Loading** copies the weekly container (`sandbox.py:347-350`): module `myAI`, executed unregistered. A bot that fails to load plays
  check/fold, and the failure is recorded in the row. `selftest` proves the audit's `@dataclass` + `from __future__ import annotations`
  trap is reproduced.
* **Sandbox emulation** (on by default for everything except the engine's examples): the state and the action pass through the real
  `state_to_json`/`action_from_json`; `SystemExit` becomes a bad action; a `BaseException` kills the emulated container so that call
  and every later call are bad actions (`sandbox.py:185-201`); an action slower than `virtual_timeout_s` is discarded.
* **Safety.** Every harness write goes through `hx/paths.py` and is refused outside this folder. `selftest`, `experiment`, `run`, `pair`
  and `confirm` take a before/after file listing of the engine repo, the submission repo and `C:\Users\ASUS\.git`, and report any change.

### Confirmatory workflow (only when a candidate is ready)

```powershell
.\run.ps1 selftest
.\run.ps1 register --id c1 --subject cand:potodds --baseline submission --field EX13 --block confirma --start 0 --count 1000 --alpha 0.05 --hypothesis "potodds beats the current bot"
.\run.ps1 confirm --id c1 --workers 4
```

## Candidates (all in `bots/`, all experimental; each design choice is a hypothesis, none reproduces an earlier measured probe)

| Spec | Policy | Assumptions recorded |
|---|---|---|
| `cand:rbb` | Clone of `examples/raise_by_big_blind_unless_raised.py:7-17`: min-raise when nobody bet more than the big blind, else check/fold | Independent re-implementation; `selftest` asserts it returns the same action as the original on 3000 fuzz states and 540 real decisions, and that the test can detect a wrong clone |
| `cand:pushfold_static` | Preflop only: shove the top `PUSH_PCT`% (15) when nobody bet above the big blind; call the top `CALL_PCT`% (15) when facing a raise; postflop check/fold | Hands ranked by unrounded Chen score (`hxlib` D1), percent = share of the 1326 combos strictly better |
| `cand:pushfold_depth` | Same, but the percentage depends on depth in big blinds: `BANDS = [(30, 8), (12, 25), (0, 50)]` | `DEPTH_MODE="own"` = (stack + bet) / big blind; `"effective"` is available. Bands are the audit's hypothesis, not tuned |
| `cand:potodds` | Passive: calls a bet only if Monte Carlo equity vs random hands (one per live opponent) beats pot odds + `MARGIN` (0.05); never raises, never bluffs | 300 fixed trials pre/post-flop, RNG seeded from the inputs (deterministic), engine evaluator, equity vs RANDOM hands (known to over-call face-up shovers) |
| `cand:potodds_minraise` | `potodds` plus: min-raise whenever nobody has bet more than the big blind | `MINRAISE_EQ=None` = unconditional, as the audit describes probe B; override e.g. `?MINRAISE_EQ=0.5` |

Every candidate has a guarded fallback (`check` if nothing to call, else `fold`) that increments `_fallbacks`; the harness reads it, and
`--strict` makes fallbacks re-raise so they show up as bad actions. Convention for the final `myAI.py`: expose `_STRICT`, `_fallbacks`,
`_fallback_log`, `_guard_fired` at module level and the runner will record them; without them health shows `n/a`.

## Smoke-test results (2026-10-23; full text in `reports/smoke-20261023T041413Z.txt`)

`selftest`: **170/170 checks pass.** `experiment smoke`: 0 bad actions, 0 fallbacks, 0 virtual timeouts, filesystem guard clean.
**These numbers are exploratory and mostly 10 pairs (the tool prints NO INFERENCE for all of them); they say the harness works, not which
bot is better.**

| EX13, seeds 0-9 | mean score | SE | mean place | decision latency p50 / p99 / max |
|---|---|---|---|---|
| `cand:rbb` | 1439 | 375 | 2.5 | 0.00 / 0.01 / 0.2 ms |
| `cand:potodds_minraise` | 1215 | 368 | 5.0 | 0.01 / 28 / 44 ms |
| `cand:potodds` | 1067 | 292 | 3.6 | 10 / 33 / 50 ms |
| `cand:pushfold_static` | 737 | 219 | 6.6 | 0.01 / 0.03 / 0.2 ms |
| `cand:pushfold_depth` | 443 | 95 | 6.8 | 0.01 / 0.04 / 0.0 ms |
| `submission` (current `myAI.py`, check/fold) | 302.5 | 3 | 3.8 | 0.00 / 0.01 / 0.0 ms |

The check/fold baseline reproduces the audit's measured ~302 (an independent check that the harness reads the same objective).
DUP28 and DUP50 ran 2 seeds each, only to prove multi-table tournaments of 28 and 50 entrants run and score correctly.

## Independent review (2026-10-23)

Three read-only reviewers (Python/silent failures, statistics/design, engine fidelity) and a verifier per high-severity finding attacked
the first version. It had a green selftest, but they found that the guards were weaker than the documentation: pairing did not check
environment or field identity, the environment fingerprint ignored the example bots, the confirmatory pins covered only a bot's main
file, `alpha` was recorded but unused, confirm blocks could be peeked at, several selftest checks could not fail, and bot health was not
shown with comparisons. All of that was fixed and now has negative tests; the full list is the `selftest` output.
A second review of the fixes (including a mutation-style audit: "if this guard were deleted, would any check fail?") found real
defects in the fixes themselves, now fixed and tested: every successful `run` exited with status 1; an interrupted write could make a
results file unreadable after a resume; `run.ps1` exited 0 when Python could not start; `compare` could not select among several
shared environment/field groups (and `experiment`/`confirm` could fail after the expensive part, burning a window); `report` pooled
different field identities; sealing was per block instead of per registration; the green stamp ignored the engine and Python and was
not revoked when a later selftest started or failed; the repeat-attempt counter reset on any edit of the candidate. The selftest grew
from 104 to 170 checks, most of them negative tests.
Deliberately NOT done: a per-seed wall-clock watchdog (a bot stuck in an infinite loop hangs the run, because the virtual timeout is
after the fact), file locking between concurrent runs, adjusting alpha for repeat confirmations or for the many comparisons printed by
`experiment`.

## M0 results (run 2026-10-24; full tables in `reports/`)

* `reports/bakeoff-20261024T134402Z.txt` (+ `bakeoff-console.log`): 6 bots x EX13 and DUP28 x 1000 seeds, block `m0dev`, 17.5 min, 0 bad actions.
* `reports/competent13-console.log`, `competent13-compare.txt`: the same 6 bots on COMPETENT13 (68 min; the MC bots face MC bots).
* `reports/m0_confirm-console.log`: two pre-registered confirmations (`ledger.jsonl`: `m0c_dup28`, `m0c_comp13`), potodds_minraise vs rbb,
  alpha 0.025 each, fresh blocks `confirmb` (DUP28, 2000 seeds) and `confirma` (COMPETENT13, 1000 seeds).
* `analysis/verify_m0dev.py` -> `reports/m0_verification_all.txt`: independent recomputation from the raw rows (no `hx` import) of seeds,
  pairing, seat rotation, places, the score formula and the paired statistics. 4 result files, no problems; its numbers equal the harness's.
  Run: `..\poker-bot\.venv\Scripts\python.exe -B -s -P analysis\verify_m0dev.py [FIELD n block count]`.

Mean score, paired against the same seeds (m0dev is EXPLORATORY): see the reports. Confirmatory: potodds_minraise - rbb = +132.0 on DUP28
(98% CI +3.8..+260.2, p=0.021 < 0.025) and +200.7 on COMPETENT13 (98% CI +117.2..+284.2). Both candidates are far above the current
check/fold `myAI` (about 300-430), which is not evidence of strength.

## M1 (standalone candidate, ablations, held-out confirmation, low-memory runner)

Full write-up with every table: `m1/RESULTS.md`; the plan that was fixed before any variant was played: `m1/PREREGISTRATION.md` (hash in the ledger).

* Candidate: `bots/m1_potodds.py` (one file, own evaluator, proven equal to the engine's on 4.6 million hands: `analysis/verify_evaluator.py`; identical decisions to M0
  `potodds_minraise`: `analysis/verify_parity.py`). Variants: `cand:m1_potodds?MARGIN=0.15`. The validated setting is **MARGIN=0.15**: it beat the M1 control
  (the M0 policy) on held-out seeds in all three fields (+64.7, +142.8, +70.9 points of mean score). The extra RANGE_PCT=30 did not hold up. Not in `myAI.py` yet.
* Safe long runs (after two host memory kills): streaming reads, committed batches, row re-verification on resume, one writer per file, safe stop (exit code 3) when free
  memory < `resources.min_free_mb`. Commands (PowerShell, from this folder):

```powershell
.\run.ps1 audit m1_replicate                                   # READ-ONLY: which stored seeds verify, which are partial; run this before any resume
.\run.ps1 experiment m1_replicate --fields DUP28 --workers 1   # resume one field; --batch-size 50 is the default; exit code 3 = stopped safely, run it again
.\run.ps1 register --id X --subject SPEC --baseline SPEC --field F --block confirmX --start 0 --count 2000 --alpha 0.0167 --hypothesis "..."
.\run.ps1 confirm --id X --workers 4
..\poker-bot\.venv\Scripts\python.exe -B -s -P analysis\analyze_m1.py --start 600 --end 2600 --only m1/advancing.json   # stage-2 rules (PYTHONHASHSEED=0)
..\poker-bot\.venv\Scripts\python.exe -B -s -P analysis\replay_check.py DUP28 m1dev cand:m1_potodds 10                    # replay stored seeds, compare
..\poker-bot\.venv\Scripts\python.exe -B -s -P analysis\runtime_gates.py                                                   # guard firings and latency of the held-out rows
```
* Evidence files: `reports/m1_*` (evaluator, parity, stage 1/2 analyses, audits before/after the kills, confirmations, runtime gates), `results/*m1dev*`, `results/*confirm{c,d,e}*`,
  `results/*.batches.jsonl` (batch records), `ledger.jsonl` (all runs, the plan hash, `run_abandoned` notes, the stage-2 decision, 12 registrations and results).
* Self-test: 200 checks (new: streaming, batch commit, kill-and-resume, forged rows, locks, memory stop with its exit code, flat memory across batches, evaluator spot-checks, M1 parity).

## Unverified claims, limitations, environment

* **Submission repo not identified.** There is no sibling repository under `C:\Users\ASUS\Pokerbot`. The only repo is `poker-bot`
  (origin `https://github.com/bit4er/poker-bot.git`, one "Initial commit"), probably both the engine copy and the official repo.
  `config.json` points `submission_repo` there and marks it UNCONFIRMED. Nothing is ever written to it.
* **Local timeouts are not enforced.** No `signal.setitimer` on Windows (`engine.py:35`). The virtual timeout is after the fact and
  cannot include Docker or JSON transfer time. All latency numbers are laptop numbers; the tournament machine is unknown.
* **No Docker or WSL here.** CPU (1), memory (512 MB), the pid limit and the shared 120 s start deadline are not emulated.
  A real sandbox run (for example in a GitHub Codespace with `poker test --snapshots`) is still required before shipping a bot.
* **Examples run in-process** (as the organiser's do); every other bot goes through the JSON emulation. In the container a bot's folder
  stays on `sys.path` and its helper modules stay imported; the harness removes both after loading so each seat gets fresh state (a
  bot that imports a sibling module lazily inside `myAI` would fail here but not there; the final `myAI.py` is a single file anyway).
* **Candidates import `poker.internals.hand.evaluate`** (an engine internal, 19-30 us per hand). Fine for a harness, not for `myAI.py`.
* **No earlier numbers are reproduced.** The audit's probes A, B and D were throwaway code that is not available. The candidates here are
  fresh implementations of the audit's descriptions; their scores will differ.
* **Field realism.** All measured fields are built from the 12 examples. The real weekly field is unknown student bots.
* **Unadjusted statistics.** `experiment` prints many comparisons with unadjusted intervals and ranks bots by mean score; treat the top
  bot as a selected winner. Only `confirm` is meant as evidence, and repeat attempts are not alpha-adjusted.
* **Stray repo.** `C:\Users\ASUS\.git` is an empty repository (no commits, no remote, no index, 43,418 orphaned loose objects from
  2026-09-07). This folder is physically inside its work tree, so `git status` run from `C:\Users\ASUS` would list `Pokerbot\harness`
  as untracked. Nothing here can be committed or pushed, but you may want to delete that `.git` yourself; the harness does not touch it
  (it only checks that it is unchanged).
* The ledger keeps `run_start` entries of runs that were interrupted or crashed while the harness was being built.

## Submission candidate (port of the M1 "F" policy)

`submission_candidate\myAI.py` is the standalone, single-file port of `bots/m1_potodds.py` with `MARGIN=0.15` (own evaluator, imports only the standard library and `poker.action/card/game_state`). Results: `m1\PORT_RESULTS.md`.
Verify:  `..\poker-bot\.venv\Scripts\python.exe -B -s -P analysis\verify_port.py` (50 checks, about 10 minutes, includes the real container entry point over JSON); regression: `.\run.ps1 experiment port_regress` then `analysis\port_regression.py`.
NOT sandbox-tested: no Docker/Podman/WSL here. Do not treat it as sandbox-ready.

## Overnight programme (2026-10-27)

`reports\overnight_report.md` is the full report. New candidate W (F plus a postflop value-raise rule, `overnight\candidate_next\myAI.py`) passed registered held-out confirmation; it is NOT sandbox-tested and does not replace `submission_candidate\myAI.py` (F) until you decide. Plans: `overnight\PREREGISTRATION_OVERNIGHT.md`, `overnight\PREREGISTRATION_O2.md`. Independent recomputation: `analysis\verify_raw.py`; port verification: `analysis\verify_port_next.py`.
