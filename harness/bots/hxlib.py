"""Shared helpers for the harness candidate bots. EXPERIMENTAL - this is not the competition bot and is not myAI.py.

Design choices (all hypotheses taken from the audit, none of them a reproduction of an earlier measured probe):
  D1  Hand strength for push/fold is the unrounded Chen formula, turned into "percent of the 1326 starting combos that are
      strictly better". A hand is "in the top X%" when that percent is < X. (The audit says earlier probes ranked by Chen.)
  D2  Equity is Monte Carlo against `n` uniformly random opponent hands and a random board completion, using the engine's
      own poker.internals.hand.evaluate (slow but verified). Ties split the pot. Trial counts are FIXED, and the RNG is
      seeded from the inputs, so a decision is a pure function of the state: reproducible across processes and hash seeds.
  D3  Pot odds use chips_in_pot (which already contains every bet, this round's included): need = pay / (pot + pay).
  D4  Cards are sorted by an explicit (rank, suit) index; Card has no ordering and set iteration order is not stable.
  D5  Preflop equity is memoised per hand class; the memo is bounded. The module is re-imported for every tournament, so no
      state leaks between tournaments.
Everything is standard library plus the engine's own packages.
"""
import random

from poker.action import Action
from poker.card import Card, Rank, Suit
from poker.internals.hand import evaluate  # engine internal: fine for a harness candidate, to be copied into myAI.py later

RI = {r: i for i, r in enumerate(Rank)}  # TWO=0 ... ACE=12 (definition order)
SI = {s: i for i, s in enumerate(Suit)}
DECK = [Card(r, s) for r in Rank for s in Suit]  # DECK[i] has rank index i // 4 and suit index i % 4


def cidx(card):
    return RI[card.rank] * 4 + SI[card.suit]


# ---------------------------------------------------------------- the state, reduced to what a decision needs

class View:
    pass


def view(state):
    me = state.my_player
    v = View()
    v.cur = max((p.chips_bet for p in state.players), default=0)  # engine current_bet: max over ALL listed players, folded included
    v.bet = me.chips_bet
    v.to_call = max(0, v.cur - v.bet)  # clipped: the push-time test builds states where our bet exceeds everyone's
    v.stack = me.chips_in_stack
    v.most = v.stack - v.to_call  # the most we can raise by on top of calling
    v.bb = state.big_blind or 1
    v.min_raise = max(1, state.min_raise or v.bb)
    v.pot = state.chips_in_pot
    v.street = len(state.community_cards)
    live = [p for p in state.players if p is not me and not p.has_folded]
    v.n_live = len(live)
    v.can_be_called = any(p.chips_in_stack > 0 for p in live)
    v.hole = sorted(cidx(c) for c in me.hole_cards)
    v.board = sorted(cidx(c) for c in state.community_cards)
    v.own_depth = (v.stack + v.bet) / v.bb
    other = max((p.chips_in_stack + p.chips_bet for p in live), default=v.stack + v.bet)
    v.eff_depth = min(v.stack + v.bet, other) / v.bb
    return v


# ---------------------------------------------------------------- actions that cannot be bad actions

def safe_default(state):
    """The engine's own fallback (myAI.py defaultAI): check when nothing is owed, otherwise fold."""
    me = state.my_player
    return Action.check() if me.chips_bet >= max(p.chips_bet for p in state.players) else Action.fold()


def check_or_fold(v):
    return Action.check() if v.to_call <= 0 else Action.fold()


def call_or_check(v):
    return Action.call() if v.to_call > 0 else Action.check()


def can_raise(v):
    return v.most > 0 and v.can_be_called  # otherwise the engine turns a raise into a call (engine.py:352-357)


def shove(v):
    return Action.raise_by(int(v.most)) if can_raise(v) else call_or_check(v)


def raise_to(v, total):
    """Raise so that our bet this round becomes `total` (clamped to the legal range). raise_by(x) puts in to_call + x."""
    if not can_raise(v):
        return call_or_check(v)
    inc = min(max(int(total - v.cur), v.min_raise), int(v.most))
    return Action.raise_by(max(1, inc))


# ---------------------------------------------------------------- hand ranking (D1)

def chen(hi, lo, suited):
    """Unrounded Chen score for rank values hi >= lo in 2..14."""
    base = {14: 10.0, 13: 8.0, 12: 7.0, 11: 6.0}.get(hi, hi / 2)
    if hi == lo:
        return max(5.0, base * 2)
    score = base + (2.0 if suited else 0.0)
    gap = hi - lo - 1
    score -= (0, 1, 2, 4)[gap] if gap <= 3 else 5
    if gap <= 1 and hi < 12:
        score += 1.0
    return score


def _build_pct():
    classes = []  # (score, key, combos)
    for hi in range(13):
        for lo in range(hi + 1):
            if hi == lo:
                classes.append((chen(hi + 2, lo + 2, False), (hi, lo, False), 6))
            else:
                classes.append((chen(hi + 2, lo + 2, True), (hi, lo, True), 4))
                classes.append((chen(hi + 2, lo + 2, False), (hi, lo, False), 12))
    assert sum(c[2] for c in classes) == 1326
    return {key: 100.0 * sum(n for s2, _, n in classes if s2 > score) / 1326 for score, key, _ in classes}


PCT = _build_pct()


def hand_key(hole):
    r1, r2 = hole[0] // 4, hole[1] // 4
    if r1 == r2:
        return (r1, r1, False)
    return (max(r1, r2), min(r1, r2), hole[0] % 4 == hole[1] % 4)


def top_pct(v):
    """Percent of starting combos strictly better than our hand (0 = the best possible hand)."""
    return PCT[hand_key(v.hole)]


# ---------------------------------------------------------------- equity (D2, D4, D5)

_EQ = {}
_EQ_LIMIT = 20000


def equity(hole, board, n_opp, trials):
    """Share of the pot we win against n_opp random hands, averaged over `trials` random completions of the board."""
    if not board:  # preflop: only the hand class matters, so canonicalise the cards and memoise
        r1, r2, suited = hand_key(hole)
        hole = [r1 * 4, r2 * 4 + (0 if suited else 1)] if r1 != r2 else [r1 * 4, r1 * 4 + 1]
    key = (tuple(hole), tuple(board), n_opp, trials)
    if key in _EQ:
        return _EQ[key]
    known = set(hole) | set(board)
    rest = [c for c in range(52) if c not in known]
    rng = random.Random(f"hx-eq|{key}")  # string seeds are hashed with sha512: independent of PYTHONHASHSEED
    need_board = 5 - len(board)
    mine = [DECK[i] for i in hole]
    fixed_board = [DECK[i] for i in board]
    won = 0.0
    for _ in range(trials):
        draw = rng.sample(rest, need_board + 2 * n_opp)
        full = fixed_board + [DECK[i] for i in draw[:need_board]]
        my_score = evaluate(mine + full)
        sharers, lost = 1, False
        for o in range(n_opp):
            s = need_board + 2 * o
            theirs = evaluate([DECK[draw[s]], DECK[draw[s + 1]]] + full)
            if theirs > my_score:
                lost = True
                break
            if theirs == my_score:
                sharers += 1
        if not lost:
            won += 1.0 / sharers
    result = won / trials
    if len(_EQ) >= _EQ_LIMIT:
        _EQ.clear()
    _EQ[key] = result
    return result


# ---------------------------------------------------------------- policies

def pushfold(state, push_pct, call_pct):
    """Preflop jam-or-fold. push_pct(v) / call_pct(v) give the percent of hands to shove / call with. Postflop: check or fold."""
    v = view(state)
    if v.n_live == 0 or v.street > 0:
        return check_or_fold(v)
    pct = top_pct(v)
    if v.cur <= state.big_blind:  # nobody has bet more than the big blind: open-shove or give up
        return shove(v) if pct < push_pct(v) else check_or_fold(v)
    return call_or_check(v) if pct < call_pct(v) else check_or_fold(v)  # facing a raise: call with the calling range


def depth_percent(v, bands, mode):
    """bands = [(minimum depth in big blinds, percent), ...] from deepest to shallowest."""
    depth = v.own_depth if mode == "own" else v.eff_depth
    for floor, pct in bands:
        if depth >= floor:
            return pct
    return bands[-1][1]


def potodds(state, margin, trials_pre, trials_post, minraise, minraise_eq):
    """Never bluffs, never raises (unless `minraise`). Calls when equity against random hands beats pot odds plus `margin`.
    minraise: also min-raise whenever nobody has bet more than the big blind; minraise_eq None = unconditionally, else only
    with at least that equity."""
    v = view(state)
    if v.n_live == 0:
        return check_or_fold(v)
    trials = trials_pre if v.street == 0 else trials_post
    if minraise and v.cur <= state.big_blind and can_raise(v):
        if minraise_eq is None or equity(v.hole, v.board, v.n_live, trials) >= minraise_eq:
            return raise_to(v, v.cur + v.min_raise)
    if v.to_call <= 0:
        return Action.check()
    pay = min(v.to_call, v.stack)
    need = pay / (v.pot + pay) if v.pot + pay > 0 else 1.0
    return Action.call() if equity(v.hole, v.board, v.n_live, trials) >= need + margin else Action.fold()
