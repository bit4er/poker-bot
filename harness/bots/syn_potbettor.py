"""Synthetic archetype POT-SIZED BETTOR (opponent for experiments; not a candidate).

"Strong" = preflop Chen score >= 7 (pair = max(5, 2 x points), else high-card points + 2 suited - gap penalty + 1 if connected/one-gap
below Q), or postflop "made" (pocket pair or a hole card that pairs the board; straights/flushes without a pair are not counted).
Strong: raise by pot + to_call (a pot-sized raise, re-raises included) whatever the action. Also a pot-sized c-bet on the flop (3 board
cards) whenever checked to. Anything else: check when free; call when the bet to call is at most one big blind; otherwise fold.
Raises are floored at the minimum raise and capped at the stack after calling; if nobody can call one it calls/checks instead.
"""
from poker.action import Action
from poker.card import Rank
from poker.game_state import GameState

_V = {r: i + 2 for i, r in enumerate(Rank)}


def myAI(state: GameState) -> Action:
    me = state.my_player
    tc = max(0, max(p.chips_bet for p in state.players) - me.chips_bet)
    left = me.chips_in_stack - tc
    a, b = sorted((_V[c.rank] for c in me.hole_cards), reverse=True)
    if a == b:
        chen = max(5.0, {14: 20, 13: 16, 12: 14, 11: 12}.get(a, a))
    else:
        chen = {14: 10, 13: 8, 12: 7, 11: 6}.get(a, a / 2) + (2 if len({c.suit for c in me.hole_cards}) == 1 else 0) - (0, 1, 2, 4, 5)[min(a - b - 1, 4)] + (1 if a - b <= 2 and a < 12 else 0)
    board = {_V[c.rank] for c in state.community_cards}
    street = len(state.community_cards)
    strong = chen >= 7 if street == 0 else (a == b or a in board or b in board)
    if strong or (street == 3 and tc == 0):
        if left > 0 and any(not p.has_folded and p.chips_in_stack > 0 for p in state.players if p is not me):
            return Action.raise_by(int(max(1, min(left, max(state.chips_in_pot + tc, state.min_raise)))))
        return Action.call() if tc else Action.check()
    if tc == 0:
        return Action.check()
    return Action.call() if tc <= state.big_blind else Action.fold()
