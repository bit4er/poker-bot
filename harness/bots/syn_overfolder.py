"""Synthetic archetype OVER-FOLDER (opponent for experiments; not a candidate). Never raises.

Rule: check when nothing is to call. Otherwise call if the Chen score of the hole cards is >= 11 (pair = max(5, 2 x points), else
high-card points + 2 suited - gap penalty + 1 if connected/one-gap below Q; that is JJ+ and AQs+, while AKo scores 10). Otherwise, preflop with the bet at most the
big blind (unraised, the BB being called), call with Chen >= 5. Every other case is a fold: any raise above the big blind preflop and
any postflop bet. Pure "steal target": a bet or raise wins the pot unless it holds a premium hand.
"""
from poker.action import Action
from poker.card import Rank
from poker.game_state import GameState

_V = {r: i + 2 for i, r in enumerate(Rank)}


def myAI(state: GameState) -> Action:
    me = state.my_player
    cur = max(p.chips_bet for p in state.players)
    if cur <= me.chips_bet:
        return Action.check()
    a, b = sorted((_V[c.rank] for c in me.hole_cards), reverse=True)
    if a == b:
        chen = max(5.0, {14: 20, 13: 16, 12: 14, 11: 12}.get(a, a))
    else:
        chen = {14: 10, 13: 8, 12: 7, 11: 6}.get(a, a / 2) + (2 if len({c.suit for c in me.hole_cards}) == 1 else 0) - (0, 1, 2, 4, 5)[min(a - b - 1, 4)] + (1 if a - b <= 2 and a < 12 else 0)
    if chen >= 11 or (not state.community_cards and cur <= state.big_blind and chen >= 5):
        return Action.call()
    return Action.fold()
