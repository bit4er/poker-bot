"""Synthetic archetype MANIAC (opponent for experiments; not a candidate).

Rule: with probability 0.7 raise by pot + to_call (pot-sized raise) with ANY two cards on every street, capped at the stack after
calling and floored at the minimum raise; otherwise call, or check when nothing is to call. It never folds. The 0.7 coin is a private
random.Random seeded from a string of the visible state, so a decision is a pure function of the state. If nobody can call a raise
(we are all-in after calling, or every other live player has no chips) it calls/checks instead, as the engine would convert it anyway.
"""
import random

from poker.action import Action
from poker.game_state import GameState

P_RAISE = 0.7


def myAI(state: GameState) -> Action:
    me = state.my_player
    tc = max(0, max(p.chips_bet for p in state.players) - me.chips_bet)
    left = me.chips_in_stack - tc
    seed = f"{sorted(map(str, me.hole_cards))}{sorted(map(str, state.community_cards))}{state.chips_in_pot}{me.chips_bet}{me.chips_in_stack}{tc}"
    if random.Random(seed).random() < P_RAISE and left > 0 and any(not p.has_folded and p.chips_in_stack > 0 for p in state.players if p is not me):
        return Action.raise_by(int(max(1, min(left, max(state.chips_in_pot + tc, state.min_raise)))))
    return Action.call() if tc else Action.check()
