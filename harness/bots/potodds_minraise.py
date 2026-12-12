"""Pot-odds candidate with minimum-raise logic (hypothesis H-B from the audit's "probe B"; a fresh implementation, NOT a reproduction).

Identical to potodds.py (calls when equity beats pot odds + MARGIN, otherwise folds) except that whenever nobody has bet more
than the big blind it min-raises. MINRAISE_EQ = None means unconditionally, as the audit's probe B was described; set
e.g. ?MINRAISE_EQ=0.5 to require 50% equity first. Min-raising an unconditional "steal" mirrors raise_by_big_blind_unless_raised
(examples/raise_by_big_blind_unless_raised.py) but, unlike it, calls bets larger than one big blind when the pot odds are right.
"""
import hxlib

MARGIN = 0.05
TRIALS_PRE = 300
TRIALS_POST = 300
MINRAISE = True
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
