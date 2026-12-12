# M3-B decomposition diagnostic - pre-registration (written 2026-10-28 ~08:05 UTC before ANY row on block m3diag)

Its SHA-256 is written to `ledger.jsonl` (event `m3b_plan`) before the first run. Not edited afterwards.

## Why
M2-A showed W loses 58.9 points (SE 17.1) to ADV_TIGHT13 (nits, over-folders, pot-bettors) while gaining elsewhere. M3-A (POS50, S2, FBR, RELPRE) produced no better arm (POS50 failed stage 2: pooled Stouffer 0.58). The question here is *mechanism only*: is W's tight-field loss caused by the postflop value raise, by its size, or by its frequency? This is a diagnostic. It cannot select, promote or confirm a candidate; any hypothesis it suggests needs its own preregistration and a fresh block.

## Design (exploratory, never evidence for adoption)
Block `m3diag` (never used), field ADV_TIGHT13, seeds 0..999 (1000 pairs). Control = W research bot `cand:ovn4_potodds?VALUE_EQ=0.7`. Arms, each differing from the control by one switch:
* D0 `cand:ovn4_potodds` (no value raise; the F-equivalent research port) - does the raise account for the loss at all.
* D1 `cand:ovn4_potodds?VALUE_EQ=0.7,VALUE_FRAC=0.5` - smaller raise.
* D2 `cand:ovn4_potodds?VALUE_EQ=0.85` - rarer raise.
Reading: report arm-minus-control diff, SE and z for each, descriptively. No advance rule and no multiplicity claim. A result is called "suggestive" only if |z| >= 2, otherwise "no signal". Health must be clean (0 bad actions, fallbacks, load errors, virtual timeouts) or the arm is reported invalid.

## Limits
One synthetic adversarial field built from the same opponent library used in development. The bot has no opponent identity or history, so a tight-field detector is not available to it; any follow-up must act on state the bot actually sees. Nothing here is sandbox-tested.

## Resources
One run at a time, 4 workers, memguard on. About 4000 tournaments, about 15 minutes.
