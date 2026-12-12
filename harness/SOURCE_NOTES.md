# Source notes: what the harness relies on in the engine

Engine repo: `C:\Users\ASUS\Pokerbot\poker-bot`, git `63af8740c6bd9d7ec6e896b05dec921883cd85a3` (origin `https://github.com/bit4er/poker-bot.git`).
Line numbers were taken from `Select-String` output and numbered listings of those exact files. `.\run.ps1 selftest` section 1 fails
if the engine's git HEAD is not the pinned commit above (`engine_pinned_head` in `config.json`) or if tracked files differ from HEAD,
which is the signal to re-read this table after a template update; it does NOT re-verify each line number itself (a reviewer did, once,
by hand: no wrong citation in about 70). Result rows carry an environment id built from an engine fingerprint (poker/, rules.yaml, the
example bots), and are never paired across different environments.

Paths are relative to the engine repo.

## The tournament and the score

| Fact | Where | Used by the harness for |
|---|---|---|
| `Tournament(*, ais, rules=None, seed=None, table_size=8)`; `ais` is `list[(name, callable)]` | `poker/internals/tournament.py:78` | the only way tournaments are built (`runner.play_one`) |
| tables = `ceil(len(ais)/table_size)`; table i gets `ais[i::count]` (so list index decides table and seat) | `tournament.py:84-91` | seat rotation: the subject's list index is `k mod n` |
| table 0 is seeded with the tournament seed, table i with the string `f"{seed}/{i}"` | `tournament.py:90` | common random numbers: decks depend only on the seed |
| `Match.rng = random.Random(seed)`; the button and one 52-card shuffle per hand are its only uses | `poker/internals/engine.py:89-90, 199-206 (shuffle at 203)` | pairing: two bots on the same seed see the same cards until play diverges |
| `Tournament.play()` runs until `is_over()` (fewer than 2 players with chips); `rules.yaml` has `hands: 0` | `tournament.py:104-108, 148-149`; `poker/internals/rules.yaml:6` | every tournament ends with one player holding all `200 x n` chips (asserted in `play_one`) |
| `standings()` returns `Result(place, name, stack, errors, table, hand, peak, score)`; places and scores are assigned at the end | `tournament.py:26-35, 166-180 (score assigned at 178)` | the ONLY source of score and placement (never `poker test` output) |
| `score = peak + 10 * (entrants + 1 - place)`, `BONUS_CHIPS = 10` | `tournament.py:13-22` | re-derived independently in `play_one` for every entrant of every tournament |
| `Seat.peak` starts at the starting stack and is `max(peak, stack)` after each hand | `engine.py:64, 274-275` | meaning of the `peak` column; busting cannot lower it |
| `Seat.errors` counts bad actions (incremented at 349); reported as `Result.errors` | `engine.py:63, 342-350`; `tournament.py:173-174` | cross-checked against the wrapper's own classification |
| `poker test` prints win rate / average chips / average place / bad actions only | `poker/internals/poker.py:397-432` | why the harness reads `standings()` instead |

## The action contract (what the engine does with what `myAI` returns)

| Fact | Where |
|---|---|
| exception, timeout, `BotProblem`, non-`Action`, or CHECK with `to_call > 0` -> counted bad action, forced check-or-fold | `engine.py:338-350, 392-411` (BotProblem at 402, Exception at 405, non-Action at 408-409) |
| RAISE becomes CALL if `stack - to_call <= 0` or nobody left can call | `engine.py:352-357` |
| CALL with nothing to call becomes CHECK; FOLD at `to_call == 0` really folds, silently | `engine.py:359-364` |
| `raise_by(x)` puts in `to_call + amount`; `amount` is rounded up to `min_raise` or made all-in when `stack - to_call < min_raise` | `engine.py:373-385` |
| `Action.raise_by` accepts any `int > 0` (so `True` is accepted in-process) | `poker/action.py:20-27, 45-46` |
| the container's JSON validator REJECTS `bool` amounts | `poker/internals/sandbox.py:106-119` (bool check at 113) |
| state built fresh per decision, only dealt seats listed, `my_player` is one list element | `engine.py:413-418` |
| `Player.__eq__` compares by value; `Card` defines no ordering | `poker/player.py:22-44`; `poker/card.py:28-40` |

## How the weekly tournament loads and runs a bot (what the harness copies)

| Fact | Where | Harness counterpart |
|---|---|---|
| module name `"myAI"`, `spec_from_file_location` + `module_from_spec` + `exec_module`, NOT registered in `sys.modules` | `sandbox.py:347-350` | `loader.load` |
| the bot's folder is appended to `sys.path` | `sandbox.py:344-345` | `loader.load` (appended, then removed) |
| any `BaseException` during load -> "couldn't be loaded" -> the bot checks/folds all tournament | `sandbox.py:355-357`, `274-281` | `Loaded.error`, `_problem_raiser` |
| per-request `time_limit`; `TimeLimitExceeded` / `(Exception, SystemExit)` become a "problem" | `sandbox.py:369-379`; `engine.py:28-49` | `runner.wrap` (post-hoc virtual timeout; SystemExit -> bad action) |
| state and action cross a JSON boundary | `sandbox.py:60-119` | `runner.wrap` round-trips both for sandboxed bots |
| `random.seed(f"{seed}/{repo}")` per bot process (287, 338-339); `--memory 512m --cpus 1` (291); `PYTHONHASHSEED=0` (294) | `sandbox.py:287, 291, 294, 338-339` | `PYTHONHASHSEED=0` is enforced; CPU/memory are NOT emulated |
| team bots go through `Sandbox.start` (252) unless `--no-sandbox` (254); extra AIs given on the command line, such as the examples, are loaded in-process (256) | `poker.py:250-256` | examples get `sandboxed=False` |
| `load_ais` names modules `poker_ai_{index}` and also does not register them | `poker.py:25-64` (name at 40, exec at 46) | same non-registration behaviour |
| `poker test` shuffles seats each match and reseeds global `random` | `poker.py:405-412` | the harness derives seat order from the seed instead |

## The push-time test (validity, not strength)

`poker/internals/score.py:22-41` builds 1000 deliberately inconsistent states; `44-69` checks only that an `Action` comes back
without an exception; `18-19` sets 1000 states and 100 points. The harness calls `check_states()` in memory
(`selftest` section 8) and never runs `poker score` (which writes `score.txt`).

## Rules the field depends on

`rules.yaml:6-8` (hands 0, stack 200, timeout 1), `17-21` (blinds every 15 hands, levels `[1,2,3,5]`), `36-39` (ante from level 4).
`poker/internals/hand.py:24-66` is the hand evaluator the candidates reuse; `poker/game_state.py:7-15` and `poker/player.py:12-50`
are the whole public state.

## Where the harness deliberately differs from the weekly tournament

1. **Timeouts are post-hoc.** `engine.time_limit` is a no-op without `signal.setitimer` (`engine.py:35`), true on this Windows
   machine. The harness measures each decision and, if it exceeds `virtual_timeout_s`, discards the action as a bad action. The bot
   is not interrupted, and the real limit also covers Docker and JSON transfer time, which cannot be measured here.
2. **No container.** Bots run in the harness process. JSON round trips and `SystemExit` handling are emulated; process isolation,
   the 512 MB limit, the 1 CPU limit and the shared 120 s start deadline are not.
3. **Global `random` is shared** between all bots in a process. It is re-seeded per tournament, and candidates must not use it
   (lint flags it); the real container seeds one global stream per bot.
4. **Examples run unsandboxed, everything else sandboxed**, mirroring `poker.py:250-256`. No student-field effects are modelled.
5. **Import state after loading.** The container leaves the bot's folder on `sys.path` and its helper modules imported for the whole
   tournament (`sandbox.py:344-345`); the harness removes both after loading so every seat starts from fresh module state. A bot that
   imports a sibling file lazily inside `myAI` would fail here but not in the container.
6. **Global `random` seeding.** The container seeds one global stream per bot process (`sandbox.py:338-339`) before loading; the
   harness reseeds the single shared stream once per tournament after loading. Candidates must not use it (lint flags it).
7. **Exceptions.** `Exception` and `SystemExit` become a bad action (`sandbox.py:377`). Any other `BaseException` ends the container
   process, after which the organiser-side bot fails permanently (`sandbox.py:185-186, 199-201`): the harness emulates that for
   sandboxed bots (that call and every later one is a bad action). For the organiser's in-process examples it propagates, as it would
   in the real run.
8. **Not modelled at all:** the 512 MB / 1 CPU / pid limits, Docker start-up and the shared 120 s load deadline, a read-only
   file system (a bot that writes a file succeeds here), and a bot that never returns (the virtual timeout is applied only after the
   call comes back).
