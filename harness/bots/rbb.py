"""Clone of examples/raise_by_big_blind_unless_raised.py (engine repo, lines 7-17), written independently.

Rule: if nobody has bet more than the big blind, raise by the minimum raise (all-in if that is all we have); if anyone has bet
more than the big blind, check if we can, otherwise fold. It never calls a raise and never re-raises.
The selftest asserts that this clone and the original return the same Action on thousands of states, so any drift is caught.
No fallback guard on purpose: a clone should fail exactly where the original fails.
"""
from poker.action import Action

# Harness convention (see README): modules expose these so the runner can read them. This clone has no fallback path.
_STRICT = False
_fallbacks = 0
_fallback_log = {}
_guard_fired = 0


def myAI(state):
    me = state.my_player
    biggest = max(p.chips_bet for p in state.players)
    to_call = biggest - me.chips_bet
    left = me.chips_in_stack - to_call
    if biggest > state.big_blind:
        return Action.check() if to_call == 0 else Action.fold()
    if left <= 0:
        return Action.call()
    return Action.raise_by(min(state.min_raise, left))
