"""Synthetic archetype NIT (opponent for experiments; not a candidate).

Chen score of the hole cards (pair = max(5, 2 x points), else high-card points + 2 suited - gap penalty + 1 if connected/one-gap below Q).
Preflop: Chen >= 8.5 and nobody has raised above the big blind (blinds/limps only): raise TO 3 big blinds. Facing a raise above the big
blind: call only with Chen >= 11, else fold. Otherwise check when free, fold when not.
Postflop: "made" = pocket pair or a hole card that pairs the board (straights/flushes without a pair are not counted). Made and checked
to: bet half the pot. Made and facing a bet: call (never re-raise). Not made: check when free, else fold.
Raises are floored at the minimum raise and capped at the stack after calling; if nobody can call one it calls/checks instead.
"""
from poker.action import Action
from poker.card import Rank
from poker.game_state import GameState

_V = {r: i + 2 for i, r in enumerate(Rank)}


def myAI(state: GameState) -> Action:
    me = state.my_player
    cur = max(p.chips_bet for p in state.players)
    tc = max(0, cur - me.chips_bet)
    left = me.chips_in_stack - tc
    a, b = sorted((_V[c.rank] for c in me.hole_cards), reverse=True)
    if a == b:
        chen = max(5.0, {14: 20, 13: 16, 12: 14, 11: 12}.get(a, a))
    else:
        chen = {14: 10, 13: 8, 12: 7, 11: 6}.get(a, a / 2) + (2 if len({c.suit for c in me.hole_cards}) == 1 else 0) - (0, 1, 2, 4, 5)[min(a - b - 1, 4)] + (1 if a - b <= 2 and a < 12 else 0)
    board = {_V[c.rank] for c in state.community_cards}
    can_raise = left > 0 and any(not p.has_folded and p.chips_in_stack > 0 for p in state.players if p is not me)

    def bet(amount):  # a legal raise, or call/check when a raise is impossible or pointless
        if not can_raise:
            return Action.call() if tc else Action.check()
        return Action.raise_by(int(max(1, min(left, max(amount, state.min_raise)))))

    if not board:
        if cur <= state.big_blind and chen >= 8.5:
            return bet(3 * state.big_blind - cur)
        if tc and cur > state.big_blind and chen >= 11:
            return Action.call()
    elif a == b or a in board or b in board:
        return Action.call() if tc else bet(state.chips_in_pot // 2)
    return Action.fold() if tc else Action.check()
