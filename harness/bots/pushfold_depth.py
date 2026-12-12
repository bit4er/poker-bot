"""Stack-depth push/fold candidate (hypothesis H-depth from the audit's "probe D": 8% / 25% / 50% by depth; this is a fresh
implementation and has NOT been shown to reproduce the audit's numbers).

Same policy as pushfold_static, but the shove and call range depends on stack depth in big blinds:
    BANDS = [(minimum depth, percent of hands), ...] from deepest to shallowest; the first band whose floor is <= depth applies.
DEPTH_MODE "own" = (our stack + our bet) / big blind, as the audit's probe used; "effective" = capped by the biggest live opponent.
"""
import hxlib

BANDS = [(30, 8.0), (12, 25.0), (0, 50.0)]
DEPTH_MODE = "own"

_STRICT = False
_fallbacks = 0
_fallback_log = {}
_guard_fired = 0


def _pct(v):
    return hxlib.depth_percent(v, BANDS, DEPTH_MODE)


def myAI(state):
    global _fallbacks
    try:
        return hxlib.pushfold(state, _pct, _pct)
    except Exception as e:
        if _STRICT:
            raise
        _fallbacks += 1
        _fallback_log[type(e).__name__] = _fallback_log.get(type(e).__name__, 0) + 1
        return hxlib.safe_default(state)
