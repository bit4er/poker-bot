"""Conservative pot-odds / equity candidate (hypothesis H-A from the audit's "probe A"; a fresh implementation, NOT a reproduction).

Passive: never bluffs and never raises. When facing a bet it calls only if its Monte Carlo equity against random opponent hands
(one per live opponent) beats the pot odds by at least MARGIN; otherwise it folds. With nothing to call it checks.
Known weakness recorded in the audit: judging a shove by equity against RANDOM hands is wrong against face-up shovers
(go_all_in_on_ace / _on_pair), whose real range is much stronger, so it calls them too often. It also never value-bets.
"""
import hxlib

MARGIN = 0.05  # H: "conservative" = require 5 points of equity above break-even
TRIALS_PRE = 300  # fixed trial counts: deterministic, and cheap enough for a many-seed bake-off
TRIALS_POST = 300
MINRAISE = False
MINRAISE_EQ = None

_STRICT = False
_fallbacks = 0
_fallback_log = {}
_guard_fired = 0


def myAI(state):
    global _fallbacks
    try:
        return hxlib.potodds(state, MARGIN, TRIALS_PRE, TRIALS_POST, MINRAISE, MINRAISE_EQ)
    except Exception as e:
        if _STRICT:
            raise
        _fallbacks += 1
        _fallback_log[type(e).__name__] = _fallback_log.get(type(e).__name__, 0) + 1
        return hxlib.safe_default(state)
