"""M1 research candidate: the M0 `potodds_minraise` policy as ONE standalone file with its own hand evaluator.

Stdlib + `poker.action` / `poker.card` only (the same interfaces myAI.py may use). It does NOT import poker.internals.hand.
Everything is a top-level literal so the harness can build one-factor variants with `cand:m1_potodds?MARGIN=0.1`.

Policy (identical to bots/potodds_minraise.py + bots/hxlib.py at the default settings; tests/parity checks prove it):
  * nobody has bet more than the big blind and we can raise  -> min-raise (MINRAISE; optionally only with equity >= MINRAISE_EQ)
  * nothing to call                                          -> check
  * facing a bet                                             -> call if equity >= pot odds + MARGIN, else fold
  Equity = share of the pot won against one uniformly random hand per live opponent, by Monte Carlo (exact enumeration of the
  river against one opponent when EXACT_RIVER). Random streams are private random.Random objects seeded from the decision's
  own inputs with a string seed (sha512, independent of PYTHONHASHSEED), so a decision is a pure function of the state.
Strategy switches, all OFF at the defaults (each is one conceptual factor for the ablations):
  EXACT_RIVER   exact river equity (1 opponent) instead of TRIALS_POST rollouts
  SHORT_BB, SHORT_EQ   at or below SHORT_BB big blinds, open by shoving (only with equity >= SHORT_EQ) instead of min-raising
  RANGE_PCT     opponents that have put in more than the big blind this round hold a hand from the top RANGE_PCT percent
                (Chen ranking) instead of a random hand
Compute guard: one monotonic-clock deadline per decision (BUDGET_S). When it passes, the rollout stops and the estimate so far is
used; `_guard_fired` counts that, it is never silent. Exceptions are counted in `_fallbacks`/`_fallback_log` and, unless _STRICT,
answered with the engine's own default action; the harness reports a non-zero count loudly.
"""
import random
import time

from poker.action import Action
from poker.card import Rank, Suit

MARGIN = 0.05
TRIALS_PRE = 300
TRIALS_POST = 300
MINRAISE = True
MINRAISE_EQ = None
EXACT_RIVER = False
SHORT_BB = 0.0
SHORT_EQ = 0.0
RANGE_PCT = 0.0
BUDGET_S = 0.2
MAX_TRIALS = 3000

_STRICT = False
_fallbacks = 0
_fallback_log = {}
_guard_fired = 0

_RI = {r: i for i, r in enumerate(Rank)}  # TWO=0 ... ACE=12 (definition order)
_SI = {s: i for i, s in enumerate(Suit)}
_SUIT = tuple(c & 3 for c in range(52))  # card index = rank * 4 + suit
_BIT = tuple(1 << (c >> 2) for c in range(52))


# ---------------------------------------------------------------- hand evaluator
# A score is one int: category << 20 | up to five 4-bit fields (rank values 2..14, most significant first). Bigger is better and
# equal ints are exactly the engine's equal tuples (poker/internals/hand.py:24-66). `unpack` turns it back into that tuple.

def _build_tables():
    straight = [0] * 8192  # best straight high card VALUE (5..14) inside a 13-bit rank mask, else 0
    top5 = [0] * 8192  # the five highest rank values of a mask, packed 4 bits each (zero padded)
    for m in range(8192):
        for high in range(12, 3, -1):
            window = 31 << (high - 4)
            if m & window == window:
                straight[m] = high + 2
                break
        else:
            if m & 4111 == 4111:  # ace, two, three, four, five: the wheel
                straight[m] = 5
        packed, got = 0, 0
        for r in range(12, -1, -1):
            if m >> r & 1:
                packed = packed << 4 | (r + 2)
                got += 1
                if got == 5:
                    break
        top5[m] = packed << 4 * (5 - got)
    return straight, top5


_STRAIGHT, _TOP5 = _build_tables()
_FIELDS = {8: 1, 7: 2, 6: 2, 5: 5, 4: 1, 3: 3, 2: 3, 1: 4, 0: 5}  # how many tuple entries follow the category


def _core(a, b, c, d):
    """Score from the four per-suit rank masks (bit r set = a card of rank index r in that suit). Cards must be distinct."""
    fm = 0
    if a.bit_count() >= 5:
        fm = a
    elif b.bit_count() >= 5:
        fm = b
    elif c.bit_count() >= 5:
        fm = c
    elif d.bit_count() >= 5:
        fm = d
    if fm:
        h = _STRAIGHT[fm]
        if h:
            return 8 << 20 | h << 16
    allm = a | b | c | d
    four = a & b & c & d
    if four:
        q = four.bit_length() - 1
        return 7 << 20 | (q + 2) << 16 | ((allm & ~(1 << q)).bit_length() + 1) << 12
    trips = a & b & c | a & b & d | a & c & d | b & c & d  # no quads here, so exactly the ranks held three times
    pairs = (a & b | a & c | a & d | b & c | b & d | c & d) & ~trips
    if trips:
        t = trips.bit_length() - 1
        rest = trips & ~(1 << t) | pairs
        if rest:
            return 6 << 20 | (t + 2) << 16 | (rest.bit_length() + 1) << 12
    if fm:
        return 5 << 20 | _TOP5[fm]
    h = _STRAIGHT[allm]
    if h:
        return 4 << 20 | h << 16
    if trips:
        t = trips.bit_length() - 1
        return 3 << 20 | (t + 2) << 16 | (_TOP5[allm & ~(1 << t)] >> 12) << 8
    if pairs:
        p = pairs.bit_length() - 1
        pairs &= ~(1 << p)
        if pairs:
            q = pairs.bit_length() - 1
            return 2 << 20 | (p + 2) << 16 | (q + 2) << 12 | ((allm & ~(1 << p) & ~(1 << q)).bit_length() + 1) << 8
        return 1 << 20 | (p + 2) << 16 | (_TOP5[allm & ~(1 << p)] >> 8) << 4
    return _TOP5[allm]


def score(cards):
    """Hot path: `cards` are 5 or more DISTINCT card indices (rank * 4 + suit). No validation."""
    m = [0, 0, 0, 0]
    for x in cards:
        m[_SUIT[x]] |= _BIT[x]
    return _core(m[0], m[1], m[2], m[3])


def score_checked(cards):
    """Same as `score` but rejects malformed input: fewer than 5 cards, a non-int or out-of-range index, or a repeated card."""
    cards = list(cards)
    if len(cards) < 5:
        raise ValueError(f"need at least 5 cards, got {len(cards)}")
    if any(type(x) is not int or not 0 <= x < 52 for x in cards):
        raise ValueError("card indices must be ints in 0..51")
    if len(set(cards)) != len(cards):
        raise ValueError("duplicate card")
    return score(cards)


def unpack(s):
    """The engine's tuple for a packed score, e.g. (8, 14) for a royal flush."""
    cat = s >> 20
    return (cat,) + tuple(s >> 4 * (4 - i) & 15 for i in range(_FIELDS[cat]))


def card_index(card):
    return _RI[card.rank] * 4 + _SI[card.suit]


# ---------------------------------------------------------------- hand ranking for the opponent-range option

def _chen(hi, lo, suited):
    base = {14: 10.0, 13: 8.0, 12: 7.0, 11: 6.0}.get(hi, hi / 2)
    if hi == lo:
        return max(5.0, base * 2)
    s = base + (2.0 if suited else 0.0)
    gap = hi - lo - 1
    s -= (0, 1, 2, 4)[gap] if gap <= 3 else 5
    if gap <= 1 and hi < 12:
        s += 1.0
    return s


def _build_pct():
    classes = []
    for hi in range(13):
        for lo in range(hi + 1):
            if hi == lo:
                classes.append((_chen(hi + 2, lo + 2, False), (hi, lo, False), 6))
            else:
                classes.append((_chen(hi + 2, lo + 2, True), (hi, lo, True), 4))
                classes.append((_chen(hi + 2, lo + 2, False), (hi, lo, False), 12))
    return {key: 100.0 * sum(n for s2, _, n in classes if s2 > sc) / 1326 for sc, key, _ in classes}


_PCT = _build_pct()


def _hand_key(x, y):
    r1, r2 = x >> 2, y >> 2
    if r1 == r2:
        return (r1, r1, False)
    return (max(r1, r2), min(r1, r2), x & 3 == y & 3)


# ---------------------------------------------------------------- the state, reduced to what a decision needs

class _View:
    pass


def _view(state):
    me = state.my_player
    v = _View()
    v.cur = max((p.chips_bet for p in state.players), default=0)  # engine current_bet: max over ALL listed players
    v.bet = me.chips_bet
    v.to_call = max(0, v.cur - v.bet)
    v.stack = me.chips_in_stack
    v.most = v.stack - v.to_call
    v.bb = state.big_blind or 1
    v.min_raise = max(1, state.min_raise or v.bb)
    v.pot = state.chips_in_pot
    v.street = len(state.community_cards)
    live = [p for p in state.players if p is not me and not p.has_folded]
    v.n_live = len(live)
    v.n_ranged = sum(1 for p in live if p.chips_bet > state.big_blind)
    v.can_be_called = any(p.chips_in_stack > 0 for p in live)
    v.hole = sorted(card_index(c) for c in me.hole_cards)
    v.board = sorted(card_index(c) for c in state.community_cards)
    v.own_depth = (v.stack + v.bet) / v.bb
    return v


def _safe_default(state):
    """The engine's own fallback (myAI.py defaultAI)."""
    me = state.my_player
    return Action.check() if me.chips_bet >= max(p.chips_bet for p in state.players) else Action.fold()


def _call_or_check(v):
    return Action.call() if v.to_call > 0 else Action.check()


def _can_raise(v):
    return v.most > 0 and v.can_be_called  # otherwise the engine turns a raise into a call (engine.py:352-357)


def _shove(v):
    return Action.raise_by(int(v.most)) if _can_raise(v) else _call_or_check(v)


def _raise_to(v, total):
    if not _can_raise(v):
        return _call_or_check(v)
    inc = min(max(int(total - v.cur), v.min_raise), int(v.most))
    return Action.raise_by(max(1, inc))


# ---------------------------------------------------------------- equity

_EQ = {}
_EQ_LIMIT = 20000
_deadline = float("inf")  # myAI sets a real deadline per decision; direct calls (tests) are unbounded


def _equity(hole, board, n_opp, trials, n_ranged=0):
    """Share of the pot we win against n_opp opponents. Memoised; an estimate cut short by the deadline is not."""
    global _guard_fired
    if not board:  # preflop only the hand class matters: canonicalise and memoise
        r1, r2 = hole[0] >> 2, hole[1] >> 2
        suited = hole[0] & 3 == hole[1] & 3
        hole = [max(r1, r2) * 4, min(r1, r2) * 4 + (0 if suited else 1)] if r1 != r2 else [r1 * 4, r1 * 4 + 1]
    known = set(hole) | set(board)
    rest = [c for c in range(52) if c not in known]
    need_board = 5 - len(board)
    n_opp = max(0, min(n_opp, (len(rest) - need_board) // 2))
    ranged = min(n_ranged, n_opp) if RANGE_PCT > 0 else 0
    exact = EXACT_RIVER and len(board) == 5 and n_opp == 1 and ranged == 0
    key = (tuple(hole), tuple(board), n_opp, trials, ranged, exact, RANGE_PCT if ranged else 0.0)  # key[:4] seeds the default stream
    if key in _EQ:
        return _EQ[key]
    if exact:
        result, complete = _exact_river(hole, board, rest), True
    else:
        result, complete = _rollouts(hole, board, rest, need_board, n_opp, trials, ranged, key)
    if complete:
        if len(_EQ) >= _EQ_LIMIT:
            _EQ.clear()
        _EQ[key] = result
    else:  # the estimate depends on the clock, so it is used once and not cached
        _guard_fired += 1
    return result


def _board_masks(cards):
    m = [0, 0, 0, 0]
    for x in cards:
        m[_SUIT[x]] |= _BIT[x]
    return m


def _exact_river(hole, board, rest):
    """Exact equity on a complete board against one uniformly random hand (every pair of the other 45 cards equally likely)."""
    base = _board_masks(board)
    mine = _board_masks(hole)
    me = _core(base[0] | mine[0], base[1] | mine[1], base[2] | mine[2], base[3] | mine[3])
    won = 0.0
    n = len(rest)
    for i in range(n - 1):
        x = rest[i]
        for j in range(i + 1, n):
            y = rest[j]
            t = list(base)
            t[_SUIT[x]] |= _BIT[x]
            t[_SUIT[y]] |= _BIT[y]
            s = _core(t[0], t[1], t[2], t[3])
            won += 1.0 if me > s else 0.5 if me == s else 0.0
    return won / (n * (n - 1) // 2)


def _rollouts(hole, board, rest, need_board, n_opp, trials, ranged, key):
    """Monte Carlo equity. Returns (equity, complete); complete is False when the deadline cut the rollout short."""
    # "hx-eq|" + (hole, board, n_opp, trials) reproduces the M0 candidates' stream exactly (same sample() calls on the same
    # ascending `rest`), which is what makes decision-for-decision parity with potodds_minraise testable.
    rng = random.Random(f"hx-eq|{key[:4]}" if not ranged else f"m1-eq|{key}")
    cap = min(trials, MAX_TRIALS)
    clock = time.monotonic
    hx, hy = hole[0], hole[1]
    fixed = _board_masks(board)
    won = 0.0
    done = 0
    for t in range(cap):
        if t & 15 == 15 and clock() > _deadline:
            break
        draw = rng.sample(rest, need_board + 2 * n_opp)
        full = _board_masks(draw[:need_board])
        for i in range(4):
            full[i] |= fixed[i]
        if ranged:
            opp = _ranged_hands(rng, rest, draw, need_board, n_opp, ranged)
        else:
            opp = [(draw[need_board + 2 * o], draw[need_board + 2 * o + 1]) for o in range(n_opp)]
        mm = list(full)
        mm[_SUIT[hx]] |= _BIT[hx]
        mm[_SUIT[hy]] |= _BIT[hy]
        mine = _core(mm[0], mm[1], mm[2], mm[3])
        sharers, lost = 1, False
        for x, y in opp:
            tt = list(full)
            tt[_SUIT[x]] |= _BIT[x]
            tt[_SUIT[y]] |= _BIT[y]
            theirs = _core(tt[0], tt[1], tt[2], tt[3])
            if theirs > mine:
                lost = True
                break
            if theirs == mine:
                sharers += 1
        if not lost:
            won += 1.0 / sharers
        done += 1
    return won / max(done, 1), done == cap


def _ranged_hands(rng, rest, draw, need_board, n_opp, ranged):
    """Opponent hole cards: the first `ranged` opponents get a hand from the top RANGE_PCT percent (rejection sampling), the others
    keep their random draw. Cards stay distinct across the board and all hands."""
    used = set(draw[:need_board])
    opp = []
    for o in range(n_opp):
        pair = (draw[need_board + 2 * o], draw[need_board + 2 * o + 1])
        if o < ranged:
            for _ in range(12):
                x, y = rng.sample(rest, 2)
                if x not in used and y not in used and _PCT[_hand_key(x, y)] < RANGE_PCT:
                    pair = (x, y)
                    break
        if pair[0] in used or pair[1] in used:  # collided with an earlier replacement: any unused random pair
            pair = tuple(rng.sample([c for c in rest if c not in used], 2))
        used.update(pair)
        opp.append(pair)
    return opp


# ---------------------------------------------------------------- the policy

def _decide(state):
    v = _view(state)
    if v.n_live == 0:
        return Action.check() if v.to_call <= 0 else Action.fold()
    trials = TRIALS_PRE if v.street == 0 else TRIALS_POST
    eq_args = (v.hole, v.board, v.n_live, trials, v.n_ranged)
    if v.cur <= state.big_blind and _can_raise(v):
        if SHORT_BB > 0 and v.own_depth <= SHORT_BB:
            if SHORT_EQ <= 0 or _equity(*eq_args) >= SHORT_EQ:
                return _shove(v)
        elif MINRAISE and (MINRAISE_EQ is None or _equity(*eq_args) >= MINRAISE_EQ):
            return _raise_to(v, v.cur + v.min_raise)
    if v.to_call <= 0:
        return Action.check()
    pay = min(v.to_call, v.stack)
    need = pay / (v.pot + pay) if v.pot + pay > 0 else 1.0
    return Action.call() if _equity(*eq_args) >= need + MARGIN else Action.fold()


def myAI(state):
    global _fallbacks, _deadline
    _deadline = time.monotonic() + BUDGET_S
    try:
        return _decide(state)
    except Exception as e:
        if _STRICT:
            raise
        _fallbacks += 1
        _fallback_log[type(e).__name__] = _fallback_log.get(type(e).__name__, 0) + 1
        return _safe_default(state)
