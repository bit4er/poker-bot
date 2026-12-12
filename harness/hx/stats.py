"""Paired comparison statistics, standard library only.

Convention everywhere: difference = A - B, where A is the candidate and B the baseline, paired by seed.
Scores are bimodal and heavy-tailed (SD is about equal to the mean). The Student-t interval is the PRIMARY one (paired differences
are averages, and the t interval kept its coverage in a seeded simulation of score-like data at n=30..100). The seeded percentile
bootstrap is a DIAGNOSTIC only: at n around 30 it under-covers on such data (about 90% for a nominal 95%). If they disagree,
collect more seeds; do not pick the more favourable one.
"""
from __future__ import annotations

import math
import random
import statistics
from statistics import NormalDist

MIN_PAIRS_FOR_INFERENCE = 30
EXPLORATORY = "EXPLORATORY (not valid evidence for a ship decision)"
CONFIRMATORY = "CONFIRMATORY (pre-registered, held-out seeds, analysed once)"


# ---- Student t distribution via the regularised incomplete beta function (Numerical Recipes, betacf)

def _betacf(a: float, b: float, x: float) -> float:
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1, a - 1
    c, d = 1.0, 1 - qab * x / qap
    d = 1 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 400):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1 + aa * d
        d = 1 / (d if abs(d) > tiny else tiny)
        c = 1 + aa / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1 + aa * d
        d = 1 / (d if abs(d) > tiny else tiny)
        c = 1 + aa / c
        c = c if abs(c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1) < 1e-14:
            break
    return h


def _betai(a: float, b: float, x: float) -> float:
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x))
    if x < (a + 1) / (a + b + 2):
        return front * _betacf(a, b, x) / a
    return 1 - front * _betacf(b, a, 1 - x) / b


def t_cdf(t: float, df: float) -> float:
    x = df / (df + t * t)
    tail = 0.5 * _betai(df / 2, 0.5, x)
    return 1 - tail if t > 0 else tail


def t_quantile(p: float, df: float) -> float:
    """Inverse of t_cdf by bisection; exact to ~1e-10 for any df >= 1."""
    if not 0 < p < 1:
        raise ValueError("p must be in (0, 1)")
    lo, hi = -1e3, 1e3
    for _ in range(200):
        mid = (lo + hi) / 2
        if t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


# ---- summaries

def mean_sd_se(xs: list[float]) -> tuple[float, float, float]:
    n = len(xs)
    m = statistics.fmean(xs)
    sd = statistics.stdev(xs) if n > 1 else float("nan")
    return m, sd, (sd / math.sqrt(n) if n > 1 else float("nan"))


def bootstrap_ci(diffs: list[float], alpha: float = 0.05, reps: int = 2000, seed: str = "hx-bootstrap") -> tuple[float, float]:
    rng = random.Random(seed)  # seeded so the same data always gives the same interval
    n = len(diffs)
    means = sorted(statistics.fmean(rng.choices(diffs, k=n)) for _ in range(reps))
    return means[int(reps * alpha / 2)], means[min(reps - 1, int(reps * (1 - alpha / 2)))]


def paired_summary(a: list[float], b: list[float], alpha: float = 0.05, evidence: str = EXPLORATORY, boot_reps: int = 2000) -> dict:
    """Paired comparison of two equally long score lists (same seeds, same order)."""
    if len(a) != len(b):
        raise ValueError(f"paired lists differ in length: {len(a)} vs {len(b)}")
    n = len(a)
    diffs = [x - y for x, y in zip(a, b)]
    out = {"n": n, "alpha": alpha, "evidence": evidence, "mean_a": statistics.fmean(a) if n else None, "mean_b": statistics.fmean(b) if n else None}
    if n < 2:
        return {**out, "note": "need at least 2 pairs"}
    m, sd, se = mean_sd_se(diffs)
    df = n - 1
    t = m / se if se > 0 else (math.inf if m > 0 else -math.inf if m < 0 else 0.0)
    crit = t_quantile(1 - alpha / 2, df)
    p = 2 * (1 - t_cdf(abs(t), df)) if math.isfinite(t) else 0.0
    sd_a, sd_b = statistics.stdev(a), statistics.stdev(b)
    try:
        rho = statistics.correlation(a, b)
    except statistics.StatisticsError:  # one list is constant
        rho = float("nan")
    return {
        **out, "mean_diff": m, "sd_diff": sd, "se": se, "t": t, "df": df, "p_two_sided": p,
        "ci_t": [m - crit * se, m + crit * se], "ci_bootstrap": list(bootstrap_ci(diffs, alpha, boot_reps)),
        "sd_a": sd_a, "sd_b": sd_b, "rho": rho, "cohens_dz": (m / sd if sd > 0 else float("nan")),
        "a_better": sum(d > 0 for d in diffs), "b_better": sum(d < 0 for d in diffs), "tied": sum(d == 0 for d in diffs),
        "relative_diff": (m / statistics.fmean(b)) if statistics.fmean(b) else float("nan"),
        "pairs_needed_for_observed_effect_80pct_power": pairs_needed(sd, abs(m), alpha) if m else None,
    }


def pairs_needed(sd_diff: float, delta: float, alpha: float = 0.05, power: float = 0.8) -> int:
    """Normal-approximation sample size for detecting a mean paired difference `delta` (two-sided)."""
    if delta <= 0:
        raise ValueError("delta must be positive")
    z = NormalDist().inv_cdf
    return math.ceil(((z(1 - alpha / 2) + z(power)) * sd_diff / delta) ** 2)


def format_summary(label: str, s: dict) -> str:
    if "mean_diff" not in s:
        return f"{label}: n={s['n']} ({s.get('note', '')})"
    lo_t, hi_t = s["ci_t"]
    lo_b, hi_b = s["ci_bootstrap"]
    if s["n"] < MIN_PAIRS_FOR_INFERENCE:  # with a handful of pairs the t interval is huge and the bootstrap is degenerate
        verdict = f"NO INFERENCE: only {s['n']} pairs (< {MIN_PAIRS_FOR_INFERENCE}); the intervals above are not meaningful and rho is unstable"
    else:
        t_excl, b_excl = (lo_t > 0 or hi_t < 0), (lo_b > 0 or hi_b < 0)
        verdict = "t-interval excludes 0" if t_excl else "t-interval includes 0"
        if t_excl != b_excl:
            verdict += " (bootstrap disagrees: collect more seeds)"
        if s["evidence"].startswith("EXPLORATORY"):
            verdict += "; UNADJUSTED for the number of comparisons made"
    return (
        f"{label}\n"
        f"    evidence    : {s['evidence']}\n"
        f"    pairs       : n={s['n']}  A better {s['a_better']}, B better {s['b_better']}, tied {s['tied']}\n"
        f"    mean score  : A={s['mean_a']:.1f}  B={s['mean_b']:.1f}\n"
        f"    A - B       : {s['mean_diff']:+.1f}  (SE {s['se']:.1f}, SD of differences {s['sd_diff']:.1f}, paired rho {s['rho']:.2f})\n"
        f"    {100 * (1 - s['alpha']):.0f}% CI (t)   : [{lo_t:+.1f}, {hi_t:+.1f}]\n"
        f"    {100 * (1 - s['alpha']):.0f}% CI (boot): [{lo_b:+.1f}, {hi_b:+.1f}]\n"
        f"    t={s['t']:.2f}, df={s['df']}, two-sided p={s['p_two_sided']:.4f}  -> {verdict}"
    )
