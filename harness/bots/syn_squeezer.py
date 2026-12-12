"""Synthetic archetype SQUEEZER / light 3-BETTOR (opponent for experiments; not a candidate). Mission 10 robustness field.

Preflop (Chen score as in syn_potbettor): unopened -> raise to 3 big blinds with Chen >= 7, else check/fold.
Facing ONE raise of at most 5 big blinds -> re-raise to 3x the bet with Chen >= 10, or with Chen >= 5 on a deterministic 30% coin (the light 3-bet); otherwise call with Chen >= 8, else fold.
Facing a bigger bet -> call only with Chen >= 12, else fold.
Postflop: "made" = pocket pair or a hole card pairing the board. Checked to -> bet two thirds of the pot when made, or on a deterministic 35% coin when not (continuation bluff).
Facing a bet -> call when made, else fold. The coin is a CRC32 of the visible state, so a decision is a pure function of the state.
Raises are floored at the minimum raise and capped at the stack after calling; if nobody can call one it calls/checks instead.
"""
import zlib

from poker.action import Action
from poker.card import Rank
from poker.game_state import GameState

_V = {r: i + 2 for i, r in enumerate(Rank)}


def _coin(state, tag, p):
    me = state.my_player
    key = repr((tag, sorted((_V[c.rank], str(c.suit)) for c in me.hole_cards), len(state.community_cards), state.chips_in_pot))
    return (zlib.crc32(key.encode()) % 1000) < p * 1000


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
    a, b = sorted((_V[c.rank] for c in me.hole_cards), reverse=True)
    if a == b:
        chen = max(5.0, {14: 20, 13: 16, 12: 14, 11: 12}.get(a, a))
    else:
        chen = {14: 10, 13: 8, 12: 7, 11: 6}.get(a, a / 2) + (2 if len({c.suit for c in me.hole_cards}) == 1 else 0) - (0, 1, 2, 4, 5)[min(a - b - 1, 4)] + (1 if a - b <= 2 and a < 12 else 0)
    board = {_V[c.rank] for c in state.community_cards}
    street = len(state.community_cards)
    if street == 0:
        if cur <= bb:  # unopened (blinds only)
            if chen >= 7:
                return _raise_to(state, 3 * bb)
            return Action.check() if tc == 0 else Action.fold()
        if cur <= 5 * bb:  # one raise in front
            if chen >= 10 or (chen >= 5 and _coin(state, "3bet", 0.30)):
                return _raise_to(state, 3 * cur)
            return Action.call() if chen >= 8 else Action.fold()
        return Action.call() if chen >= 12 else Action.fold()
    made = a == b or a in board or b in board
    if tc == 0:
        if made or _coin(state, "cbet", 0.35):
            return _raise_to(state, cur + max(bb, (2 * state.chips_in_pot) // 3))
        return Action.check()
    return Action.call() if made else Action.fold()
