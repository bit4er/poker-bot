# Port of the validated F candidate (2026-10-25)

Nothing outside `C:\Users\ASUS\Pokerbot\harness\` was changed. `myAI.py` in the engine repo (sha256 prefix `7B97AAFB7B3BD37C`), the engine repo (HEAD 63af874, clean), Git remotes and `C:\Users\ASUS\.git` are untouched. Nothing was committed, pushed or installed.

## The candidate

`submission_candidate\myAI.py` - 11,054 bytes, 295 lines, sha256 `de1fec881c47aea702ec485ffe62852039a2bef35895363a4599419a303c0a62`, harness snapshot `myAI-c7129ec49b46`.

* Imports exactly: `random`, `time`, `poker.action`, `poker.card`, `poker.game_state`. No harness code, no `poker.internals`.
* Entry point `myAI(state: GameState) -> Action`. `MARGIN = 0.15`, `TRIALS_PRE = TRIALS_POST = 300`, `BUDGET_S = 0.2`, original min-raise logic, same evaluator tables, same Monte Carlo stream (`random.Random(f"hx-eq|{key}")`).
* Removed from `bots/m1_potodds.py` (all OFF for F, so no behavioural change): `EXACT_RIVER`, `SHORT_BB`/`SHORT_EQ`, `RANGE_PCT` (and its Chen-ranking code), `MINRAISE_EQ`, `MINRAISE`, `MAX_TRIALS`. Kept for the harness: `_STRICT`, `_fallbacks`, `_guard_fired`.
* Strategy, parameters and thresholds were not tuned.

## Correctness: `analysis/verify_port.py`, `reports/port_verification.txt` - 50 checks, 0 failed

(`reports/port_verification_run1.txt` is the first run: 49 of 50; the one failure was my own check flagging the local variable `hx` as a harness reference. Fixed in the checker, not the port. The container memory figure in run 1 was also wrong - it measured the venv launcher process - and was corrected before the final run.)

* Evaluator against `poker.internals.hand.evaluate`, new seeds: all 2,598,960 five-card hands, 1,000,000 seven-card, 200,000 six-card, 20,000 eight/nine-card, 828,863 restricted-pool hands: 0 mismatches; also 0 differences from the M1 candidate's int scores. 28 hand-derived cases and 10 ordering/tie cases agree with the rules of poker. 500,000 ordering pairs (13,421 ties): identical sign. `score_checked` rejects 8/8 malformed hands.
* Policy against `cand:m1_potodds?MARGIN=0.15` (both `_STRICT`): identical Action and bit-identical equity on 1,000 + 9,000 push-test states, 20,000 wide edge states (2-9 seats, empty stacks, all-in spots, bets above the blind, no live opponent, odd `min_raise`) and all 4,899 decisions in 40 EX13 + 8 DUP28 tournaments. 0 differences. 0 fallbacks, 0 guard firings.
* Contract: every action legal; every raise within 1..(stack - to_call), only when someone can call, only in unopened pots. 1,216 all-in raises in the edge states behaved correctly.
* Interface: the engine's `check_states` (1,000 states) 0 failures with `_STRICT` on and off; 4,000 actions survive `action_to_json` -> JSON -> `action_from_json` unchanged (no bool/float amounts); six degenerate states (one hole card, hole card on board, no opponents, zero blind, ...) get a legal Action without an exception; global `random` state untouched; loaded as module `myAI`, unregistered, exactly like `sandbox.py:347-350`.
* The REAL container entry point `python -m poker.internals.sandbox <myAI.py> 1.0 <seed>` (same module the Docker image runs, without Docker), JSON over stdin/stdout, `PYTHONHASHSEED=0`: ready message, 1,000 requests, 0 problems, every reply accepted by the host's `action_from_json` and equal to the in-process decision, empty stderr.
* Determinism: 600 decisions plus their exact equity estimates hash identically under `PYTHONHASHSEED` 0 / 1 / 4242 / 31337; cold and warm memo give the same decisions.

## Runtime (this laptop only; one process; not the container)

| measure | result |
|---|---|
| import of `myAI.py` (7 fresh interpreters) | median 19.4 ms, max 21.7 ms; +1.5 MiB working set (16.3 -> 17.8) |
| container process working set (stub 16.0 MiB) | 18.0 MiB after load, 18.1 MiB after 1,000 decisions |
| decision latency, memo cleared, 3,000 push-test states | p50 2.75, p99 6.8, p99.9 8.4, max 8.9 ms |
| worst case: 8 live opponents, facing a bet, memo cleared, 600 states | p50 5.9, p99 10.5, max 11.2 ms |
| in a game (shadowed tournaments) | p99 6.8 ms, max 9.1 ms |
| regression run, 3 x 1,000 tournaments (328,606 decisions) | p99 7.5-8.2 ms, max 26.6 ms |
| container round trip incl. JSON and pipes | p50 2.2, p99 6.0, max 8.8 ms |

Preliminary local gates (p99 < 100 ms, max < 250 ms, zero guard firings): met with a wide margin. This does NOT show the sandbox's 1 s limit is met: 1 CPU, 512 MB, Docker and the unknown image's Python version were not reproduced.

## Strategic regression: `port_regress`, block `portdev` (fresh seeds, never used before; development evidence, NOT a confirmation window)

1,000 seeds per field, paired, 4 workers, batches of 50; `reports/port_regress-*.txt`, `reports/port_regression_analysis.txt` (recomputed from the raw rows by `analysis/port_regression.py`).

* **Identity with the frozen F reference: score, place, peak chips and bad-action count identical on 1000/1000 seeds in each of EX13, DUP28 and COMPETENT13_M1 (3,000/3,000).** The M0 `potodds_minraise` snapshot and the M1 control again scored identically seed by seed, as in M1.
* Health: 0 bad actions, 0 fallbacks, 0 guard firings, 0 virtual timeouts, 0 load errors for the port.

| field | port mean | port - M1 control / M0 (95% CI, p) | port - rbb clone (95% CI, p) | place port / control / rbb |
|---|---|---|---|---|
| EX13 | 1109.4 | +149.6 [+83, +216] p<0.0001 | +131.5 [+48, +215] p=0.0020 | 4.56 / 5.51 / 3.33 |
| DUP28 | 1580.4 | +211.4 [+85, +338] p=0.0011 | +297.2 [+145, +449] p=0.0001 | 9.29 / 11.20 / 6.13 |
| COMPETENT13_M1 | 1015.4 | +58.2 [-10, +126] p=0.094 | +322.7 [+252, +393] p<0.0001 | 5.33 / 6.09 / 4.37 |

Reading: the sign and size agree with M1 (held-out F - control: +65, +143, +71). COMPETENT13_M1 is the weakest field and its interval includes 0 at 1,000 seeds, as expected for a +50 to +70 effect with SE about 35; the confirmed evidence for that field is the M1 held-out window, not this run. As in M1, rbb finishes with a better mean place in EX13 and DUP28, while the port wins larger stacks (higher peak, higher P(win)).

## Sandbox and submission readiness

Genuinely unavailable here (checked): `docker`, `podman`, `nerdctl`, `gh`, `lima`, `colima`, `multipass`, VirtualBox, VMware, QEMU not on PATH; `wsl.exe` is only the stub ("The Windows Subsystem for Linux is not installed"); Windows optional-feature state needs elevation and was not queried. The competitions repo's `results/run.sh` and the `wai-results` image are not present locally. No real sandbox run was possible. **Sandbox readiness is NOT claimed; it remains an unresolved deployment gate.**

Not testable locally: the 1 CPU / 512 MB / 1 s per-decision limits, container start-up under the shared 120 s deadline, the image's Python version (the port needs `int.bit_count`, i.e. Python >= 3.10; the engine's `pyproject.toml` declares `>=3.10`), `signal`-based timeouts (a no-op on Windows), and which repository is the official submission target.

## Next concrete action before submission

Run the port in the real sandbox: copy `submission_candidate\myAI.py` over `myAI.py` in the official submission repository (a user-approved step; not done here), push, and let the repository's push-time test and a sandboxed tournament run it; or run it under the competitions repo's Docker image. Only after the push-time test passes and one sandboxed run shows 0 bad actions and decision times well under 1 s is it ready.
