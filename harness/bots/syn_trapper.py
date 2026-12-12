"""Synthetic archetype TRAPPER (opponent for experiments; not a candidate). Mission 10 robustness field.

Preflop (Chen score as in syn_potbettor): unopened -> raise to 3 big blinds with Chen >= 8, but with Chen >= 11 (premium) only CALL/CHECK (slow-play); facing a raise -> call with Chen >= 11,
re-raise ALL-IN with Chen >= 14 when the bet is above 8 big blinds, else fold.
Postflop: "made" = pocket pair or a hole card pairing the board; "strong" = made AND (a pocket pair, or the paired board card is the highest board card).
With a strong hand it CHECKS when checked to on the flop and turn (trap) and bets the pot on the river; facing a bet with a strong hand it raises ALL-IN (check-raise); with a merely made hand it
calls; otherwise it checks when free and calls only bets of at most one big blind.
Raises are floored at the minimum raise and capped at the stack after calling; if nobody can call one it calls/checks instead.
"""
from poker.action import Action
from poker.card import Rank
from poker.game_state import GameState

_V = {r: i + 2 for i, r in enumerate(Rank)}


def _raise_to(state, target):
    me = state.my_player
    cur = max(p.chips_bet for p in state.players)
    tc = max(0, cur - me.chips_bet)
    left = me.chips_in_stack - tc
    if left > 0 and any(not p.has_folded and p.chips_in_stack > 0 for p in state.players if p is not me):
        return Action.raise_by(int(max(1, min(left, max(target - cur, state.min_raise)))))
    return Action.call() if tc else Action.check()


def myAI(state: GameState) -> Action:
    me = state.my_player
    bb = state.big_blind or 1
    cur = max(p.chips_bet for p in state.players)
    tc = max(0, cur - me.chips_bet)
    left = me.chips_in_stack - tc
    a, b = sorted((_V[c.rank] for c in me.hole_cards), reverse=True)
    if a == b:
        chen = max(5.0, {14: 20, 13: 16, 12: 14, 11: 12}.get(a, a))
    else:
        chen = {14: 10, 13: 8, 12: 7, 11: 6}.get(a, a / 2) + (2 if len({c.suit for c in me.hole_cards}) == 1 else 0) - (0, 1, 2, 4, 5)[min(a - b - 1, 4)] + (1 if a - b <= 2 and a < 12 else 0)
    board = {_V[c.rank] for c in state.community_cards}
    street = len(state.community_cards)
    if street == 0:
        if cur <= bb:
            if chen >= 11:
                return Action.check() if tc == 0 else Action.call()  # slow-play the premium hand
            if chen >= 8:
                return _raise_to(state, 3 * bb)
            return Action.check() if tc == 0 else Action.fold()
        if chen >= 14 and cur > 8 * bb:
            return _raise_to(state, cur + max(left, state.min_raise))  # all-in
        return Action.call() if chen >= 11 else Action.fold()
    made = a == b or a in board or b in board
    top = max(board) if board else 0
    strong = made and (a == b or a == top or b == top)
    if tc == 0:
        if strong and street == 5:
            return _raise_to(state, cur + max(bb, state.chips_in_pot))  # river: bet the pot
        return Action.check()  # trap on the flop and turn, or nothing to bet
    if strong:
        return _raise_to(state, cur + max(left, state.min_raise))  # check-raise all-in
    if made:
        return Action.call()
    return Action.call() if tc <= bb else Action.fold()
