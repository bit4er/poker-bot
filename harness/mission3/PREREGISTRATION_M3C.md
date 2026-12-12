# M3-C - pre-registration (written 2026-10-28 ~08:10 UTC before ANY row on block m3c)

Its SHA-256 is written to `ledger.jsonl` (event `m3c_plan`) before the first run. Not edited afterwards; deviations are logged as deviations.

## Origin of the hypothesis (disclosure)
M3-B (exploratory, block `m3diag`, ADV_TIGHT13, 1000 pairs, arm minus W): D0 no value raise +54.4 (SE 24.2, z 2.25); D1 half-size raise +3.9 (SE 13.0, z 0.30); D2 `VALUE_EQ=0.85` +62.7 (SE 21.2, z 2.96). So W's 59-point loss to ADV_TIGHT13 tracks the *frequency* of its postflop value raise, not its size. The hypothesis was formed after seeing M3-B and after seeing M2-A's ADV_TIGHT13 result; D2 was the better of two informative arms. Its effect size is therefore expected to shrink on fresh seeds (selection and regression to the mean). An earlier development sweep (overnight_report.md) found `VALUE_EQ=0.8` about flat (-2 points) on EX13/DUP28/COMPETENT13_M1; `VALUE_EQ=0.85` has not been tested on the fields where W gains over F.

## Single arm, single control
* Control: W research bot `cand:ovn4_potodds?VALUE_EQ=0.7` (ovn4 default-parity with ovn3, 44/44 checks).
* Arm V85: `cand:ovn4_potodds?VALUE_EQ=0.85`. No other arm, value, combination or later-added arm.

## Fresh block `m3c` (never used), paired seeds 0..N-1
ADV_TIGHT13 1500, EX13 1500, COMPETENT13_M1 1000, SMALLN6 1000, MIRROR_MIX13 600, ADV_COMP13 1000, DUP50 600. One sequential experiment, 4 workers, memguard on. Estimated 55-70 minutes.

## Decision rule ("stage-2 better"; experimental, not a confirmation)
V85 is stage-2 better iff ALL hold:
1. ADV_TIGHT13: diff > 0 with one-sided z >= 1.645 AND diff >= +20 points.
2. Non-inferiority on the six other fields: no field z <= -1.96 (two-sided 5%), AND the Stouffer Z over those six fields >= -0.5.
3. Health clean on every field (no bad action, fallback, load error, virtual timeout; a guard firing counts only if the arm's slowest decision reached 250 ms).
Otherwise the verdict is "not better" (rule 1 fails: the M3-B signal did not replicate) or "tight-field gain at a cost elsewhere" (rule 2 fails). The diffs on the other six fields are reported individually; "improved" is claimed only for a field whose own z >= 1.96.

## If stage-2 better
Only then, and only if >= 90 minutes remain before 11:15 UTC and `.\run.ps1 selftest` is green: one-shot registered confirmation windows (new blocks chosen before registering), V85 vs W-research, alpha 0.05, with ADV_TIGHT13 as the P2-style field and the P1 fields as in M2-A. Adopted at most as "confirmed refinement of W (experimental, no standalone port, no sandbox test)". A standalone port (a separately named file, never overwriting F or W), its own parity verification against ovn4 and a runtime check are all still needed before any competition use, and no sandbox test exists.

## What this does not show
The opponent library is the development library. Equity vs random hands is the only strength measure. Local latency is not container latency. W and F are untouched. Screen/diagnostic numbers (M3-B) are never evidence.
