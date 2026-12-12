"""OVN9 research candidate (mission 7). PARENT: bots/ovn8_potodds.py sha256 30e3e7c9778ac761425f1ea44ef9fd10cbf681bed63f7662968b10ba12390543.
Parent plus MINBET_ADAPT / MB_PRIOR / MB_W0 / MB_THR (off by default): the min-bet spot is priced only once W's own re-raises into min-bets have been
seen to fail within the tournament. Rationale and exact semantics: mission7/make_ovn9.py.
The OVN8 docstring follows.

OVN8 research candidate (mission 7). PARENT: bots/ovn7_potodds.py sha256 dd1d745431950421ec2224ef9a33c33c1815f2d177b0aeee0a58cecd676e79c6.
Parent plus MINBET_PRICED / MINBET_MARGIN (off by default): a postflop bet of at most one big blind is priced like any other bet instead of being
treated as an unopened pot. Rationale and exact semantics: mission7/make_ovn8.py.
The OVN7 docstring follows.

OVN7 research candidate family (mission 7). PARENT: bots/ovn6_potodds.py sha256 bde880ceced34083cf80e43f27f7ed70cac87679c540ccbe824fdeab3f3aeded.
Parent plus the TIGHT-TABLE GATE (TIGHT_L, TIGHT_PRIOR, TIGHT_W0, TIGHT_VALUE_EQ, TIGHT_BARREL2_EQ, TIGHT_BARREL3_EQ; all off by default)
and a corrected within-hand tracker. Rationale and exact semantics: mission7/make_ovn7.py.
The OVN6 docstring follows.

OVN6 research candidate family (mission 7). PARENT: bots/ovn5_potodds.py sha256 c1f12b8f3a27bec26d7184dfe366e0d9552255e06a4e4f0058cf4eb997c44bf5.
Parent plus BARREL ESCALATION: BARREL2_EQ / BARREL3_EQ = the equity needed for the 2nd / 3rd+ value raise of the same hand (None =
off). With both None every decision is bit-identical to ovn5 (proof: mission7 parity runs). Rationale: mission7/make_ovn6.py.
The OVN5 docstring follows.

OVN5 diagnostic copy (mission 7). PARENT: bots/ovn4_potodds.py sha256 46d62cef06a94f6ab889342ed86b05d6d5ef6743ee8e47b8ff94d04b2eb55c4f.
Parent plus a decision LOGGER, OFF unless the env var HX_M7_LOG names a directory (one JSON line per decision, one file per module
load = per tournament). The logger runs after the decision inside try/except and only reads state, so every decision is
bit-identical to ovn4 whether or not it is on. The OVN4 docstring follows.

OVN4 research candidate (mission 3). PARENT: bots/ovn3_potodds.py sha256 8f83aa4e50b29de7af842126f9364e5ab2d09fca680782b512a52f35eb960b81.
Parent copy plus FOUR groups of switches, ALL OFF by default, so with them off every decision is bit-identical to ovn3_potodds
(proof: mission3/verify_ovn4_parity.py). Hypotheses are in mission2/research/m3_hypotheses.json (strategist panel wf_40914bdd-633):
  FB-RAISE   RERAISE_POST_ONLY=True    the existing RERAISE_EQ rule (facing a bet, equity >= RERAISE_EQ -> raise) fires only postflop.
             RERAISE_JAM_SPR=x         when that raise fires and our remaining stack <= x * (pot + amount to call), shove instead.
  S2         SHOVE_MARGIN=m            preflop, facing an all-in (every live player at the current bet is all-in), nobody left to act
             SHOVE_BB, SHOVE_PAY_FRAC  behind, bet <= SHOVE_BB big blinds and the call costs <= SHOVE_PAY_FRAC of our stack: the call
                                       margin is m instead of MARGIN.
  H-POS1     OPEN_PCT=p, OPEN_K=k      unopened preflop, we are not a blind and >= k live opponents have not yet acted (a blind or
                                       nothing in): do not open (check/fold) unless our Chen percentile (0 = best) <= p.
             MINRAISE_REL_PRE_ONLY     makes the existing MINRAISE_REL gate apply preflop only (the control arm for H-POS1).
  _stats     also counts reraise_post, jam, shove_margin_applied, pos_gate_blocked.
The OVN3 docstring follows.

OVN3 research candidate (mission 2): a copy of bots/ovn2_potodds.py plus ONE switch, OFF by default (PENDING_W = 1.0), so with it
off every decision is bit-identical to ovn2_potodds (proof: mission2/verify_ovn3_parity.py):
  PENDING_W   in the facing-a-bet call test only, opponents that have not yet matched the current bet and still have chips
              (chips_bet < cur and stack > 0: "pending", they act after us) count only PENDING_W each as random-hand opponents:
              n_eff = max(1, n_live - int((1 - PENDING_W) * n_pending + 0.5)). PENDING_PRE_ONLY restricts this to preflop.
              Motivation: F/W count players who may still fold behind us as live random hands (AA facing a shove with 3 pending
              behind has equity .553 vs 4 random hands, below need + margin, so F folds it). Open, value and re-raise branches untouched.
  _stats      also counts pending_applied.
The OVN2 docstring follows.

OVN2 research candidate: a copy of bots/ovn_potodds.py (same evaluator, same equity stream, same switches) plus two bet-sizing
switches, ALL OFF by default; with them off every decision and every equity estimate is bit-identical to bots/ovn_potodds.py and
therefore to `cand:m1_potodds?MARGIN=0.15` (analysis/verify_ovn2.py proves it). New in OVN2 (unopened pot only, i.e. v.cur <= big blind
and a raise can be called):
  VALUE_PRE_EQ, VALUE_PRE_BB   PREFLOP only (street 0): equity >= VALUE_PRE_EQ raises TO int(VALUE_PRE_BB * big blind) chips instead of
                         min-raising (never below the minimum raise, capped by the stack, as _raise_to does). Evaluated first, before
                         the SHORT_BB / MINRAISE branches.
  VALUE2_EQ, VALUE2_FRAC   POSTFLOP only (street > 0): a second, larger value tier checked BEFORE VALUE_EQ: equity >= VALUE2_EQ raises to
                         cur + max(min_raise, int(VALUE2_FRAC * pot)).
  _stats        also counts value_pre and value2.
Everything from here on is the OVN docstring. The OVN switches (all off by default) are:
  MARGIN_MULT   call iff equity >= need * (1 + MARGIN_MULT) + m, m = the margin in force, need = pay / (pot + pay)
  MINRAISE_REL  the min-raise additionally needs equity * (n_live + 1) >= MINRAISE_REL (equity relative to a fair share)
  VALUE_EQ, VALUE_FRAC   unopened pot, postflop only: equity >= VALUE_EQ raises to cur + max(min_raise, int(VALUE_FRAC * pot)) instead
                         of min-raising
  RERAISE_EQ, RERAISE_FRAC   facing a bet: equity >= RERAISE_EQ (and a raise can be called) raises to
                         cur + max(min_raise, int(RERAISE_FRAC * (pot + pay))) instead of calling
  MARGIN_SHORT, SHORT_M   M = (stack + bet) / (small blind + big blind + players * ante) (big blind if that is 0); at M <= SHORT_M
                         the call test uses MARGIN_SHORT as its margin
  _stats        dict of integer fire counters (opens, open_gate_blocked, value_raise, reraise, calls, folds_facing_bet, checks,
                short_margin_applied, fold_in_band, fold_in_band_short) for the orchestrator; bookkeeping only, it can never raise or
                alter a decision.
Everything below is the m1_potodds docstring.

M1 research candidate: the M0 `potodds_minraise` policy as ONE standalone file with its own hand evaluator.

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
import json
import os
import random
import time

from poker.action import Action
from poker.card import Rank, Suit

MARGIN = 0.15
TRIALS_PRE = 300
TRIALS_POST = 300
MINRAISE = True
MINRAISE_EQ = None
MARGIN_MULT = 0.0
MINRAISE_REL = None
VALUE_EQ = None
VALUE_FRAC = 0.75
BARREL2_EQ = None  # equity needed for the SECOND value raise of a hand (None = VALUE_EQ)
BARREL3_EQ = None  # ... for the third and later ones (None = the second's threshold)
TIGHT_L = None  # tight-table gate: tight iff the running raise-share estimate L < TIGHT_L (None = gate off)
TIGHT_PRIOR = 0.34  # L before any evidence: a LOOSE table, so W's behaviour is unchanged until tightness is observed
TIGHT_W0 = 8.0  # weight of that prior, in observed (raiser + folder) players
TIGHT_VALUE_EQ = None  # first value raise's equity bar in a tight table (None = VALUE_EQ)
TIGHT_BARREL2_EQ = None  # second (None = the first's)
TIGHT_BARREL3_EQ = None  # third and later (None = the second's)
VALUE_PRE_EQ = None
VALUE_PRE_BB = 3.0
VALUE2_EQ = None
VALUE2_FRAC = 1.0
PENDING_W = 1.0
PENDING_PRE_ONLY = True
RERAISE_EQ = None
RERAISE_FRAC = 0.75
RERAISE_POST_ONLY = False
RERAISE_JAM_SPR = None
SHOVE_MARGIN = None
SHOVE_BB = 8.0
SHOVE_PAY_FRAC = 0.30
OPEN_PCT = None
OPEN_K = 4
MINRAISE_REL_PRE_ONLY = False
MINBET_PRICED = False  # postflop bets of at most one big blind are priced like any bet (not treated as an unopened pot)
MINBET_MARGIN = None  # call margin for those small bets (None = MARGIN)
MINBET_ADAPT = False  # price the min-bet spot only once our own re-raises into min-bets have been seen to fail
MB_PRIOR = 0.9  # prior success rate of such a re-raise (the hand ends: opponents fold)
MB_W0 = 3.0  # weight of that prior, in observed re-raises
MB_THR = 0.65  # priced iff the running success estimate is below this
MARGIN_SHORT = None
SHORT_M = 10.0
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
_STAT_KEYS = ("opens", "open_gate_blocked", "value_raise", "reraise", "calls", "folds_facing_bet", "checks", "short_margin_applied",
              "fold_in_band", "fold_in_band_short", "value_pre", "value2", "pending_applied", "reraise_post", "jam", "shove_margin_applied",
              "pos_gate_blocked")
_stats = dict.fromkeys(_STAT_KEYS, 0)
_H = None  # hole cards of the hand being played (barrel tracking)
_S = -1  # street of our previous decision in this hand
_nval = 0  # value raises already made in this hand
_tR = 0.0  # raisers seen at our first preflop decisions
_tN = 0.0  # raisers + folders seen there
_mb_pend = False  # a re-raise into a min-bet is awaiting its outcome
_mb_n = 0  # observed outcomes
_mb_s = 0.0  # of which successes (the hand ended)


def _stat(key):
    """Bump a fire counter. Bookkeeping only: it must never raise or influence a decision."""
    try:
        _stats[key] = _stats.get(key, 0) + 1
    except Exception:
        pass


# ---------------------------------------------------------------- mission 7 decision logger (diagnostics only)

_LOGF = None  # None = not opened yet, False = logging off
_RUNID = None


def _log_open():
    global _LOGF, _RUNID
    try:
        d = os.environ.get("HX_M7_LOG")
        if not d:
            _LOGF = False
            return
        os.makedirs(d, exist_ok=True)
        _RUNID = f"{os.getpid()}-{time.time_ns()}"
        _LOGF = open(os.path.join(d, _RUNID + ".jsonl"), "a", buffering=1, encoding="utf-8")
    except Exception:
        _LOGF = False


def _log(state, act, before):
    """One JSON line: the decision's inputs, its equity (same memoised call the policy uses), the action and which counter fired."""
    try:
        v = _view(state)
        me = state.my_player
        trials = TRIALS_PRE if v.street == 0 else TRIALS_POST
        eq = _equity(v.hole, v.board, v.n_live, trials, v.n_ranged) if v.n_live else None
        fired = [k for k, n in _stats.items() if n != before.get(k, 0)]
        rec = {"s": v.street, "n": v.n_live, "c": v.cur, "tc": v.to_call, "pot": v.pot, "st": v.stack, "b": v.bet, "bb": v.bb,
               "mr": v.min_raise, "w": v.stack + v.bet, "h": v.hole, "eq": None if eq is None else round(eq, 4),
               "k": act.kind.value, "a": act.amount, "f": fired,
               "pl": [[p.chips_bet, p.chips_in_stack, 1 if p.has_folded else 0, 1 if p is me else 0] for p in state.players]}
        _LOGF.write(json.dumps(rec, separators=(",", ":")) + "\n")
    except Exception:
        pass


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
    v.n_pending = sum(1 for p in live if p.chips_bet < v.cur and p.chips_in_stack > 0)
    v.can_be_called = any(p.chips_in_stack > 0 for p in live)
    v.n_yet_to_act = sum(1 for p in live if p.blind is not None or p.chips_bet == 0)  # H-POS1: blinds + seats with nothing in
    v.facing_allin = bool(live) and all(p.chips_in_stack == 0 for p in live if p.chips_bet == v.cur)  # S2: every cur-bettor is all-in
    v.hole = sorted(card_index(c) for c in me.hole_cards)
    v.board = sorted(card_index(c) for c in state.community_cards)
    v.own_depth = (v.stack + v.bet) / v.bb
    return v


def _track(state):
    """Hand tracker. A new hand starts when the hole cards change or the street goes backwards. At the first preflop decision of a hand
    the table's raise-share evidence is updated (raisers above the big blind vs folders among the other players)."""
    global _H, _S, _nval, _tR, _tN, _mb_pend, _mb_n, _mb_s
    me = state.my_player
    h = tuple(sorted(card_index(c) for c in me.hole_cards))
    st = len(state.community_cards)
    if _mb_pend:  # outcome of our last re-raise into a min-bet: hand ended (new hand now) = success, otherwise we are acting again = failure
        _mb_pend = False
        _mb_n += 1
        if h != _H or st < _S:
            _mb_s += 1.0
    if h != _H or st < _S:
        _nval = 0
        if st == 0:
            bb = state.big_blind or 1
            r = f = 0
            for p in state.players:
                if p is not me:
                    if p.has_folded:
                        f += 1
                    elif p.chips_bet > bb:
                        r += 1
            _tR += r
            _tN += r + f
    _H, _S = h, st


def _mb_failing():
    """True once our re-raises into min-bets have been seen to fail: running success estimate below MB_THR."""
    return MINBET_ADAPT and (_mb_s + MB_PRIOR * MB_W0) / (_mb_n + MB_W0) < MB_THR


def _mb_arm():
    global _mb_pend
    _mb_pend = True


def _tight():
    """True when the table looks tight: the running estimate of the raise share is below TIGHT_L."""
    if TIGHT_L is None:
        return False
    return (_tR + TIGHT_PRIOR * TIGHT_W0) / (_tN + TIGHT_W0) < TIGHT_L


def _bump_nval():
    global _nval
    _nval += 1


def _value_thr():
    if _tight():
        _stat("tight_mode")
        t = VALUE_EQ if TIGHT_VALUE_EQ is None else TIGHT_VALUE_EQ
        if _nval >= 1 and TIGHT_BARREL2_EQ is not None:
            t = TIGHT_BARREL2_EQ
        if _nval >= 2 and TIGHT_BARREL3_EQ is not None:
            t = TIGHT_BARREL3_EQ
        return t
    t = VALUE_EQ
    if _nval >= 1 and BARREL2_EQ is not None:
        t = BARREL2_EQ
    if _nval >= 2 and BARREL3_EQ is not None:
        t = BARREL3_EQ
    return t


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

def _mratio(state, v):
    """M = (stack + bet) / (small blind + big blind + players * ante); the big blind if that is not positive. Never raises."""
    try:
        den = state.small_blind + state.big_blind + len(state.players) * (state.ante or 0)
        return (v.stack + v.bet) / (den if den > 0 else v.bb)
    except Exception:
        return float("inf")


def _decide(state):
    v = _view(state)
    if v.n_live == 0:
        return Action.check() if v.to_call <= 0 else Action.fold()
    trials = TRIALS_PRE if v.street == 0 else TRIALS_POST
    eq_args = (v.hole, v.board, v.n_live, trials, v.n_ranged)
    got = []  # the equity of this decision, computed lazily and at most once (a guard-cut estimate is not memoised)

    def eq():
        if not got:
            got.append(_equity(*eq_args))
        return got[0]

    mb_spot = v.street > 0 and v.to_call > 0 and 0 < v.cur <= state.big_blind
    minbet = mb_spot and (MINBET_PRICED or _mb_failing())
    if minbet and MINBET_ADAPT and not MINBET_PRICED:
        _stat("mb_adapt_priced")
    if mb_spot and not minbet and MINBET_ADAPT and _can_raise(v):
        _mb_arm()
    if v.cur <= state.big_blind and not minbet and _can_raise(v):
        if (OPEN_PCT is not None and v.street == 0 and state.my_player.blind is None and v.n_yet_to_act >= OPEN_K
                and _PCT[_hand_key(v.hole[0], v.hole[1])] > OPEN_PCT):
            _stat("pos_gate_blocked")
            return Action.check() if v.to_call <= 0 else Action.fold()
        if VALUE_PRE_EQ is not None and v.street == 0 and eq() >= VALUE_PRE_EQ:
            _stat("value_pre")
            return _raise_to(v, int(VALUE_PRE_BB * state.big_blind))
        if VALUE2_EQ is not None and v.street > 0 and eq() >= VALUE2_EQ:
            _stat("value2")
            return _raise_to(v, v.cur + max(v.min_raise, int(VALUE2_FRAC * v.pot)))
        if VALUE_EQ is not None and v.street > 0 and eq() >= VALUE_EQ:
            if eq() >= _value_thr():
                _bump_nval()
                _stat("value_raise")
                return _raise_to(v, v.cur + max(v.min_raise, int(VALUE_FRAC * v.pot)))
            _stat("barrel_blocked")
        if SHORT_BB > 0 and v.own_depth <= SHORT_BB:
            if SHORT_EQ <= 0 or eq() >= SHORT_EQ:
                return _shove(v)
        elif MINRAISE:
            rel_on = MINRAISE_REL is not None and (v.street == 0 or not MINRAISE_REL_PRE_ONLY)
            if (MINRAISE_EQ is None or eq() >= MINRAISE_EQ) and (not rel_on or eq() * (v.n_live + 1) >= MINRAISE_REL):
                _stat("opens")
                return _raise_to(v, v.cur + v.min_raise)
            _stat("open_gate_blocked")
    if minbet and VALUE_EQ is not None and _can_raise(v) and eq() >= VALUE_EQ:
        _stat("value_raise_minbet")
        return _raise_to(v, v.cur + max(v.min_raise, int(VALUE_FRAC * v.pot)))
    if v.to_call <= 0:
        _stat("checks")
        return Action.check()
    pay = min(v.to_call, v.stack)
    need = pay / (v.pot + pay) if v.pot + pay > 0 else 1.0
    if RERAISE_EQ is not None and (v.street > 0 or not RERAISE_POST_ONLY) and eq() >= RERAISE_EQ and _can_raise(v):
        if RERAISE_JAM_SPR is not None and v.most <= RERAISE_JAM_SPR * (v.pot + pay):
            _stat("jam")
            return _shove(v)
        _stat("reraise_post" if v.street > 0 else "reraise")
        return _raise_to(v, v.cur + max(v.min_raise, int(RERAISE_FRAC * (v.pot + pay))))
    m, ratio = (MINBET_MARGIN if (minbet and MINBET_MARGIN is not None) else MARGIN), _mratio(state, v)
    if (SHOVE_MARGIN is not None and v.street == 0 and v.n_pending == 0 and v.facing_allin and v.cur <= SHOVE_BB * v.bb
            and pay <= SHOVE_PAY_FRAC * (v.stack + v.bet)):
        m = SHOVE_MARGIN
        _stat("shove_margin_applied")
    if MARGIN_SHORT is not None and ratio <= SHORT_M:
        m = MARGIN_SHORT
        _stat("short_margin_applied")
    n_eff = v.n_live
    if PENDING_W < 1.0 and v.n_pending and (v.street == 0 or not PENDING_PRE_ONLY):
        n_eff = max(1, v.n_live - int((1 - PENDING_W) * v.n_pending + 0.5))
    if n_eff != v.n_live:
        _stat("pending_applied")
        e = _equity(v.hole, v.board, n_eff, trials, min(v.n_ranged, n_eff))
    else:
        e = eq()
    if e >= need * (1 + MARGIN_MULT) + m:
        _stat("calls")
        return Action.call()
    _stat("folds_facing_bet")
    if e >= need:
        _stat("fold_in_band")
        if ratio <= SHORT_M:
            _stat("fold_in_band_short")
    return Action.fold()


def myAI(state):
    global _fallbacks, _deadline
    if _LOGF is None:
        _log_open()
    _deadline = time.monotonic() + BUDGET_S
    before = dict(_stats) if _LOGF else None
    try:
        _track(state)
        act = _decide(state)
    except Exception as e:
        if _STRICT:
            raise
        _fallbacks += 1
        _fallback_log[type(e).__name__] = _fallback_log.get(type(e).__name__, 0) + 1
        act = _safe_default(state)
    if _LOGF:
        _log(state, act, before)
    return act
