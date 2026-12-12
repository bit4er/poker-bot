"""Static push/fold baseline (hypothesis H-static from the audit's top-X% probe family; this is a fresh implementation).

Preflop only, ranked by unrounded Chen score (hxlib D1):
  * nobody has bet more than the big blind -> shove all-in with the top PUSH_PCT% of starting hands, otherwise check/fold;
  * facing a bigger bet                    -> call with the top CALL_PCT% of hands, otherwise fold;
  * after the flop                         -> check, or fold if there is a bet.
Parameters are plain top-level constants so a variant is made with the spec override, e.g. cand:pushfold_static?PUSH_PCT=8.
"""
import hxlib

PUSH_PCT = 15.0
CALL_PCT = 15.0

_STRICT = False
_fallbacks = 0
_fallback_log = {}
_guard_fired = 0


def myAI(state):
    global _fallbacks
    try:
        return hxlib.pushfold(state, lambda v: PUSH_PCT, lambda v: CALL_PCT)
    except Exception as e:
        if _STRICT:
            raise
        _fallbacks += 1
        _fallback_log[type(e).__name__] = _fallback_log.get(type(e).__name__, 0) + 1
        return hxlib.safe_default(state)
