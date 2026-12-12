"""Verification of bots/ovn2_potodds.py: OVN (= the F policy plus the OVN switches) plus VALUE_PRE_EQ/VALUE_PRE_BB and VALUE2_EQ/VALUE2_FRAC, all off.

  1. DEFAULT PARITY: default ovn2_potodds against F (m1_potodds?MARGIN=0.15) AND against default ovn_potodds: identical Action and bit-identical
     equity on the 1,000 push-test states of seed 0, 9,000 of seed 1, 20,000 wide edge states, and every decision of 20 EX13 tournaments
     (shadow technique, block ovn2par); zero fallbacks/guard.
  2. EVERY EXISTING SWITCH at one setting: cand:ovn_potodds?X and cand:ovn2_potodds?X give identical Actions (and identical old counters) on 3,000 push states.
  3. THE NEW SWITCHES (and one everything-on setting): legality, contract, zero fallbacks/guard, counters fire only in their own spot, engine
     check_states with _STRICT on.
  4. UNIT TESTS on crafted states: arithmetic of both new switches (stack cap, min-raise floor, tie at the threshold, street restrictions, precedence).
  5. DETERMINISM under PYTHONHASHSEED 0/1/4242 (subprocesses).
  6. LATENCY of the slowest configuration (everything on), memo cleared.
  7. The _stats counters: plain ints, consistent, and unable to change a decision.
Deterministic. One process (plus 3 short determinism children). Stdout is the report; exit status 1 if any check fails.
Run:  ..\\poker-bot\\.venv\\Scripts\\python.exe -B -s -P analysis\\verify_ovn2.py
"""
import ast, collections, hashlib, json, os, random, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
from hx import loader, runner  # noqa: E402
from hx.engine import load_engine  # noqa: E402

cfg = json.load(open(os.path.join(HARNESS, "config.json"), encoding="utf-8"))
E = load_engine(cfg["engine_repo"])
F_SPEC = "cand:m1_potodds?MARGIN=0.15"
N_SPEC = "cand:ovn_potodds"
O_SPEC = "cand:ovn2_potodds"
O_PATH = os.path.join(HARNESS, "bots", "ovn2_potodds.py")
failures, checks = [], 0
ALL_ON = "cand:ovn2_potodds?MARGIN=0.05,MARGIN_MULT=0.5,MINRAISE_REL=1.0,VALUE_PRE_EQ=0.6,VALUE2_EQ=0.85,VALUE_EQ=0.7,RERAISE_EQ=0.85,MARGIN_SHORT=0.25"  # slowest: equity needed everywhere
OLD_KEYS = ("opens", "open_gate_blocked", "value_raise", "reraise", "calls", "folds_facing_bet", "checks", "short_margin_applied", "fold_in_band", "fold_in_band_short")


def check(name, ok, detail=""):
    global checks
    checks += 1
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  -- {detail}" if detail else ""), flush=True)
    if not ok:
        failures.append(name)


def fresh(spec):
    ld = loader.load(E, loader.resolve(spec, cfg), strict=True)
    assert ld.error is None, ld.error
    return ld


def q(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(p * len(xs)))]


def legal(state, action):
    """What the engine needs: an Action, a plain int > 0 raise amount, and no check while facing a bet."""
    if not isinstance(action, E.Action):
        return "not an Action"
    me = state.my_player
    to_call = max(p.chips_bet for p in state.players) - me.chips_bet
    if action.kind is E.Action.Kind.CHECK and to_call > 0:
        return "check facing a bet"
    if action.kind is E.Action.Kind.RAISE and (type(action.amount) is not int or action.amount <= 0):
        return f"bad raise amount {action.amount!r}"
    if action.kind is E.Action.Kind.CALL and to_call <= 0:
        return "call with nothing to call"
    if action.kind is E.Action.Kind.FOLD and to_call <= 0:
        return "fold with nothing to call"
    return None


def contract(state, action):
    """A raise never asks for more than the stack after calling and only when somebody can call it. (No unopened-only clause: VALUE/RERAISE
    switches may raise in any spot where a raise is possible.)"""
    if action.kind is not E.Action.Kind.RAISE:
        return None
    me = state.my_player
    cur = max(p.chips_bet for p in state.players)
    most = me.chips_in_stack - max(0, cur - me.chips_bet)
    if not 1 <= action.amount <= most:
        return f"raise {action.amount} outside 1..{most}"
    if not any(p.chips_in_stack > 0 for p in state.players if p is not me and not p.has_folded):
        return "raise although nobody left can call"
    return None


def edge_state(rng):
    """Wider than the engine's own generator: 2-9 seats, stacks of 0, short stacks, all-in spots, bets above the blind, odd min_raise."""
    deck = [E.Card(r, s) for r in E.Rank for s in E.Suit]
    rng.shuffle(deck)
    hole = {deck.pop(), deck.pop()}
    board = {deck.pop() for _ in range(rng.choice([0, 0, 3, 4, 5]))}
    n = rng.randint(2, 9)
    bb = rng.choice([2, 3, 4, 6, 8, 10, 15, 20, 30, 50])
    cur = rng.choice([0, bb, bb, 2 * bb, rng.randint(1, 300), rng.randint(bb, 1000)])
    stack = lambda: rng.choice([0, rng.randint(0, 40), rng.randint(0, 400), rng.randint(0, 2000)])  # noqa: E731
    blinds = [E.Blind.SMALL, E.Blind.BIG] + [None] * 7
    rng.shuffle(blinds)
    me = E.MyPlayer(blind=blinds[0], chips_in_stack=stack(), chips_bet=rng.choice([0, 0, bb, rng.randint(0, cur) if cur else 0]), hole_cards=hole)
    others = [E.Player(blind=blinds[i + 1], has_folded=rng.random() < 0.3, chips_in_stack=stack(), chips_bet=rng.choice([0, cur, cur, bb, rng.randint(0, cur) if cur else 0]))
              for i in range(n - 1)]
    players = [me] + others
    rng.shuffle(players)
    pot = sum(p.chips_bet for p in players) + rng.choice([0, rng.randint(0, 600)])
    return E.GameState(my_player=me, players=players, chips_in_pot=pot, community_cards=board, small_blind=bb // 2, big_blind=bb,
                       min_raise=rng.choice([None, bb, max(bb, cur), rng.randint(1, 200)]), ante=rng.choice([0, 0, bb // 2, bb]))


def push_states(count, seed):
    rng = random.Random(seed)
    return [E.score_mod.sample_state(rng) for _ in range(count)]


def edge_states(count, seed):
    rng = random.Random(seed)
    return [edge_state(rng) for _ in range(count)]


def describe(state):
    me = state.my_player
    return {"hole": sorted(map(repr, me.hole_cards)), "board": len(state.community_cards), "stack": me.chips_in_stack, "bet": me.chips_bet,
            "others": [(p.chips_bet, p.chips_in_stack, p.has_folded) for p in state.players if p is not me], "pot": state.chips_in_pot, "bb": state.big_blind}


def eq_of(mod, state):
    v = mod._view(state)
    if not v.n_live:
        return None
    return mod._equity(v.hole, v.board, v.n_live, mod.TRIALS_PRE if v.street == 0 else mod.TRIALS_POST, v.n_ranged)


# ------------------------------------------------------------------------------------------------ child (determinism)
def child():
    rng = random.Random("digest/ovn2")
    ld = fresh(ALL_ON)
    h = hashlib.sha256()
    for _ in range(600):
        s = E.score_mod.sample_state(rng)
        h.update(repr(ld.fn(s)).encode())
        e = eq_of(ld.module, s)
        h.update(repr(e).encode())
    print(h.hexdigest())


# ------------------------------------------------------------------------------------------------ crafted states
DECK = [E.Card(r, s) for r in E.Rank for s in E.Suit]
RK = {c: i for i, c in enumerate("23456789TJQKA")}
SK = {c: i for i, c in enumerate("shdc")}


def cards(text):
    return [DECK[RK[t[0]] * 4 + SK[t[1]]] for t in text.split()]


def mk(hole, board="", stack=1000, bet=0, others=((1000, 0, False),), pot=0, bb=10, sb=5, ante=0, min_raise=None):
    """others: (stack, bet, folded) tuples."""
    me = E.MyPlayer(blind=None, chips_in_stack=stack, chips_bet=bet, hole_cards=set(cards(hole)))
    ps = [E.Player(blind=None, has_folded=f, chips_in_stack=s, chips_bet=b) for s, b, f in others]
    return E.GameState(my_player=me, players=[me] + ps, chips_in_pot=pot, community_cards=set(cards(board)), small_blind=sb, big_blind=bb, min_raise=min_raise, ante=ante)


def kind(a):
    return a.kind.value


def main():
    t_start = time.perf_counter()
    print(f"== files: {O_PATH}  sha256 {hashlib.sha256(open(O_PATH, 'rb').read()).hexdigest()}")
    F, N, O = fresh(F_SPEC), fresh(N_SPEC), fresh(O_SPEC)
    R, W, M = F.module, N.module, O.module
    check("modules loaded (names 'myAI', unregistered, _STRICT on)", "myAI" not in sys.modules and R._STRICT and W._STRICT and M._STRICT)
    check("harness lint finds nothing in bots/ovn2_potodds.py", loader.lint(O_PATH) == [], str(loader.lint(O_PATH)))
    tree = ast.parse(open(O_PATH, encoding="ascii").read())
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.add(node.module)
    check("imports are exactly random, time, poker.action, poker.card; the file is ASCII", imports == {"random", "time", "poker.action", "poker.card"}, str(sorted(imports)))
    defaults = dict(MARGIN=0.15, MARGIN_MULT=0.0, MINRAISE_REL=None, VALUE_EQ=None, VALUE_FRAC=0.75, VALUE_PRE_EQ=None, VALUE_PRE_BB=3.0, VALUE2_EQ=None, VALUE2_FRAC=1.0,
                    RERAISE_EQ=None, RERAISE_FRAC=0.75, MARGIN_SHORT=None, SHORT_M=10.0, MINRAISE=True, MINRAISE_EQ=None, EXACT_RIVER=False, SHORT_BB=0.0, SHORT_EQ=0.0,
                    RANGE_PCT=0.0, TRIALS_PRE=300, TRIALS_POST=300, BUDGET_S=0.2, MAX_TRIALS=3000)
    check("defaults: MARGIN=0.15 and every switch off (new: VALUE_PRE_EQ=None, VALUE_PRE_BB=3.0, VALUE2_EQ=None, VALUE2_FRAC=1.0)",
          all(getattr(M, k) == v and type(getattr(M, k)) is type(v) for k, v in defaults.items()), str({k: getattr(M, k) for k in defaults if getattr(M, k) != defaults[k]}))
    shared = [k for k in vars(W) if k.isupper() and not k.startswith("_") and k not in ("VALUE_PRE_EQ", "VALUE_PRE_BB", "VALUE2_EQ", "VALUE2_FRAC")]
    check("every public constant of OVN has the same value in OVN2", all(getattr(W, k) == getattr(M, k) for k in shared), f"{len(shared)} constants")
    check("_STAT_KEYS = OVN's keys + value_pre, value2", tuple(M._STAT_KEYS) == tuple(W._STAT_KEYS) + ("value_pre", "value2") and set(M._stats) == set(M._STAT_KEYS), str(M._STAT_KEYS))

    # -------------------------------------------------------------------------------------------- 1
    print("\n== 1. default parity against F (cand:m1_potodds?MARGIN=0.15) and against default OVN: Action AND equity, strict")
    first = []

    def compare(label, states):
        n = diff = eqd = diff_n = eqd_n = bad = 0
        kinds = collections.Counter()
        for s in states:
            a_f, a_n, a_o = R.myAI(s), W.myAI(s), M.myAI(s)
            n += 1
            kinds[kind(a_o)] += 1
            if a_f != a_o or a_n != a_o:
                diff += a_f != a_o
                diff_n += a_n != a_o
                if len(first) < 4:
                    first.append((label, describe(s), repr(a_f), repr(a_n), repr(a_o)))
            e_o = eq_of(M, s)
            eqd += eq_of(R, s) != e_o
            eqd_n += eq_of(W, s) != e_o
            bad += legal(s, a_o) is not None
        check(f"{label}: {n:,} states, Action differs from F on {diff}, from OVN on {diff_n}; equity differs from F on {eqd}, from OVN on {eqd_n}; illegal {bad}",
              diff == diff_n == eqd == eqd_n == bad == 0, str(dict(kinds)) + (f"; first {first[:2]}" if first else ""))

    t0 = time.perf_counter()
    compare("push-test states, seed 0 (the 1,000 of check_states)", push_states(1000, 0))
    compare("push-test states, seed 1", push_states(9000, 1))
    compare("wide edge states, seed 2", edge_states(20000, 2))
    check("zero fallbacks and zero guard firings in F, OVN and the default OVN2", all(m._fallbacks == m._guard_fired == 0 for m in (R, W, M)), f"{time.perf_counter() - t0:.0f} s")
    check("default OVN2 never fired a new counter", M._stats["value_pre"] == 0 and M._stats["value2"] == 0 and M._stats["value_raise"] == 0, str({k: v for k, v in M._stats.items() if v}))

    print("\n  -- every decision of the subject in 20 EX13 tournaments (block ovn2par), shadowing F and OVN with default OVN2")
    fd = runner.field_def(cfg, "EX13")
    bots = runner.field_bots(cfg, fd)
    o_spec = loader.resolve(O_SPEC, cfg)
    tally = collections.Counter()
    ex = []
    t0 = time.perf_counter()
    for k in range(20):
        ros = runner.derive_roster(fd, "ovn2par", k)
        names = runner.entrant_names(ros["order_specs"], {**bots, runner.SUBJECT: o_spec})
        f_ld, n_ld, o_ld = fresh(F_SPEC), fresh(N_SPEC), fresh(O_SPEC)

        def shadow(state, f_ld=f_ld, n_ld=n_ld, o_ld=o_ld):
            a_f = f_ld.fn(state)
            a_n = n_ld.fn(state)
            a_o = o_ld.fn(state)
            tally["seen"] += 1
            if a_f != a_o or a_n != a_o:
                tally["diff_act"] += 1
                if len(ex) < 3:
                    ex.append((describe(state), repr(a_f), repr(a_n), repr(a_o)))
            e_o = eq_of(o_ld.module, state)
            tally["diff_eq"] += eq_of(f_ld.module, state) != e_o or eq_of(n_ld.module, state) != e_o
            tally["bad"] += legal(state, a_o) is not None
            return a_o

        ais = []
        for spec, name in zip(ros["order_specs"], names):
            if spec == runner.SUBJECT:
                ais.append((name, shadow))
            else:
                ld = loader.load(E, bots[spec], strict=True)
                ais.append((name, runner.wrap(E, ld, cfg, runner.Diag())))
        random.seed(f"EX13/ovn2par/{k}")
        tour = E.Tournament(ais=ais, rules=E.Rules(), seed=ros["seed"])
        tour.play()
        assert tour.is_over()
        tally["fallback+guard"] += sum(m._fallbacks + m._guard_fired for m in (f_ld.module, n_ld.module, o_ld.module))
    check(f"{tally['seen']:,} decisions in 20 EX13 tournaments: identical Action to F and OVN ({tally['diff_act']} differ), bit-identical equity ({tally['diff_eq']} differ)",
          tally["diff_act"] == 0 and tally["diff_eq"] == 0, f"{time.perf_counter() - t0:.0f} s" + (f"; first {ex}" if ex else ""))
    check("every in-play action legal; zero fallbacks and zero guard firings", tally["bad"] == 0 and tally["fallback+guard"] == 0, str(dict(tally)))

    # -------------------------------------------------------------------------------------------- 2
    print("\n== 2. every existing switch at one setting: cand:ovn_potodds?X vs cand:ovn2_potodds?X on 3,000 push-test states")
    S2 = push_states(3000, 31)
    memo_n, memo_o = {}, {}  # one equity memo per family; the memo key holds trials/ranged/exact/RANGE_PCT, so settings cannot collide
    old_settings = ["MARGIN=0.2", "MARGIN=0.05,MARGIN_MULT=0.5", "MINRAISE=False", "MINRAISE_EQ=0.4", "MINRAISE_REL=1.0", "VALUE_EQ=0.7", "VALUE_EQ=0.8,VALUE_FRAC=0.5",
                    "RERAISE_EQ=0.85", "RERAISE_EQ=0.9,RERAISE_FRAC=1.5", "MARGIN_SHORT=0.25", "SHORT_BB=12.0,SHORT_EQ=0.5", "EXACT_RIVER=True", "RANGE_PCT=30.0",
                    "TRIALS_PRE=100,TRIALS_POST=150", "MARGIN=0.05,MARGIN_MULT=0.5,MINRAISE_REL=1.0,VALUE_EQ=0.7,RERAISE_EQ=0.85,MARGIN_SHORT=0.25"]
    for st in old_settings:
        t0 = time.perf_counter()
        ln, lo = fresh(f"{N_SPEC}?{st}"), fresh(f"{O_SPEC}?{st}")
        ln.module._EQ, lo.module._EQ = memo_n, memo_o
        diff = sdiff = 0
        for s in S2:
            a_n, a_o = ln.fn(s), lo.fn(s)
            diff += a_n != a_o
        sdiff = sum(ln.module._stats[k] != lo.module._stats[k] for k in OLD_KEYS)
        fired = {k: v for k, v in lo.module._stats.items() if v}
        check(f"{st}: Action differs on {diff} of {len(S2):,}, old counters differ in {sdiff}, fallbacks {ln.module._fallbacks}/{lo.module._fallbacks}, guard {ln.module._guard_fired}/{lo.module._guard_fired}",
              diff == 0 and sdiff == 0 and lo.module._fallbacks == ln.module._fallbacks == 0 and lo.module._guard_fired == ln.module._guard_fired == 0
              and lo.module._stats["value_pre"] == lo.module._stats["value2"] == 0, f"{time.perf_counter() - t0:.0f} s; fired {fired}")

    # -------------------------------------------------------------------------------------------- 3
    print("\n== 3. the new switches: 3,000 push-test + 5,000 wide edge states, then check_states with _STRICT on")
    S = push_states(3000, 11) + edge_states(5000, 12)
    f_actions = [R.myAI(s) for s in S]
    shared_eq = {}
    new_settings = ["VALUE_PRE_EQ=0.6", "VALUE_PRE_EQ=0.6,VALUE_PRE_BB=2.5", "VALUE2_EQ=0.85", "VALUE2_EQ=0.85,VALUE2_FRAC=0.5", "VALUE_EQ=0.7,VALUE2_EQ=0.85",
                    "MARGIN=0.05,MARGIN_MULT=0.5,MINRAISE_REL=1.0,VALUE_PRE_EQ=0.6,VALUE2_EQ=0.85,VALUE_EQ=0.7,RERAISE_EQ=0.85,MARGIN_SHORT=0.25"]
    for st in new_settings:
        t0 = time.perf_counter()
        ld = fresh(f"{O_SPEC}?{st}")
        mod = ld.module
        mod._EQ = shared_eq
        n_bad = n_diff = n_where = 0
        first_bad = None
        for s, a_f in zip(S, f_actions):
            before = (mod._stats["value_pre"], mod._stats["value2"])
            a = ld.fn(s)
            after = (mod._stats["value_pre"], mod._stats["value2"])
            v = mod._view(s)
            if after[0] != before[0] and not (v.street == 0 and v.cur <= s.big_blind):
                n_where += 1  # value_pre must fire only preflop in an unopened pot
            if after[1] != before[1] and not (v.street > 0 and v.cur <= s.big_blind):
                n_where += 1
            n_diff += a != a_f
            lg, ct = legal(s, a), contract(s, a)
            if lg or ct:
                n_bad += 1
                first_bad = first_bad or (lg or ct, describe(s), repr(a))
        fails = E.score_mod.check_states(ld.fn)
        fired = {k: v for k, v in mod._stats.items() if v}
        check(f"{st}: {len(S):,} states legal+contract ({n_bad} violations), counters fired in the wrong spot {n_where}, check_states {len(fails)} failures, fallbacks {mod._fallbacks}, guard {mod._guard_fired}",
              n_bad == 0 and n_where == 0 and not fails and mod._fallbacks == 0 and mod._guard_fired == 0, str(first_bad or fails[:1]))
        want = [k for k, name in (("value_pre", "VALUE_PRE_EQ"), ("value2", "VALUE2_EQ")) if name in st]
        check(f"{st}: the switch is live (differs from F on {n_diff} of {len(S):,}; counters {', '.join(f'{k}={mod._stats[k]}' for k in want)})", n_diff > 0 and all(mod._stats[k] > 0 for k in want),
              f"{time.perf_counter() - t0:.0f} s; fired {fired}")

    # -------------------------------------------------------------------------------------------- 4
    print("\n== 4. unit tests on crafted states")

    def dec(over, state):
        """Decision of a fresh OVN2 with the given constants overridden (setattr on its own private module copy)."""
        ld = fresh(O_SPEC)
        for k_, v_ in over.items():
            assert hasattr(ld.module, k_), k_
            setattr(ld.module, k_, v_)
        return ld.fn(state), ld.module

    def same_as_f(state):
        return F.fn(state) == O.fn(state) and N.fn(state) == O.fn(state) and eq_of(R, state) == eq_of(M, state)

    def unit(name, cases, states=()):
        bad = [d for d, ok in cases if not ok]
        off = [i for i, s in enumerate(states) if not same_as_f(s)]
        check(f"{name}" + (f" (+ default OVN2 == OVN == F on {len(states)} states)" if states else ""), not bad and not off, "; ".join(bad) + (f"; differs on states {off}" if off else ""))

    def raised(a, amount):
        return kind(a) == "raise" and a.amount == amount

    # ---- T1 VALUE_PRE_EQ / VALUE_PRE_BB. bb 10; unopened = nobody above the big blind. raise_by(x) from cur 10 means a total bet of 10 + x.
    p_aa = mk("As Ad", others=((1000, 10, False),), pot=15, min_raise=10)  # facing the blind, to_call 10
    p_72 = mk("7s 2d", others=((1000, 10, False),), pot=15, min_raise=10)
    p_bb = mk("As Ad", bet=10, others=((1000, 10, False),), pot=20, min_raise=10)  # big blind, limped pot, check is free
    p_short = mk("As Ad", stack=22, others=((1000, 10, False),), pot=15, min_raise=10)  # most = 22 - 10 = 12
    p_nomin = mk("As Ad", others=((1000, 10, False),), pot=15, min_raise=None)  # min_raise falls back to the big blind
    p_opened = mk("As Ad", others=((1000, 30, False),), pot=35, min_raise=20)  # somebody already raised to 30
    p_allin = mk("As Ad", others=((0, 10, False),), pot=15, min_raise=10)  # nobody can call a raise
    p_small = mk("As Ad", bb=3, sb=1, others=((1000, 3, False),), pot=4, min_raise=3)
    p_multi = mk("As Ad", others=((1000, 10, False), (1000, 10, False), (1000, 0, False)), pot=25, min_raise=10)
    ep = eq_of(M, p_aa)
    cases = [(f"AA preflop equity {ep:.3f} >= 0.6, 72o {eq_of(M, p_72):.3f} < 0.6", ep >= 0.6 > eq_of(M, p_72))]
    a, mod = dec({"VALUE_PRE_EQ": 0.6}, p_aa)
    cases.append((f"BB 3.0: raise TO 30 = raise_by 20: {a!r}", raised(a, 20) and mod._stats["value_pre"] == 1 and mod._stats["opens"] == 0))
    cases.append(("BB 2.5: TO int(25) = 25 = raise_by 15", raised(dec({"VALUE_PRE_EQ": 0.6, "VALUE_PRE_BB": 2.5}, p_aa)[0], 15)))
    cases.append(("BB 5.0: TO 50 = raise_by 40", raised(dec({"VALUE_PRE_EQ": 0.6, "VALUE_PRE_BB": 5.0}, p_aa)[0], 40)))
    cases.append(("BB 1.5: TO 15 = raise_by 5 is below the min raise 10 -> floor 10", raised(dec({"VALUE_PRE_EQ": 0.6, "VALUE_PRE_BB": 1.5}, p_aa)[0], 10)))
    cases.append(("BB 1.0: TO 10 = raise_by 0 -> floor 10", raised(dec({"VALUE_PRE_EQ": 0.6, "VALUE_PRE_BB": 1.0}, p_aa)[0], 10)))
    cases.append(("BB 0.0: TO 0 -> floor 10", raised(dec({"VALUE_PRE_EQ": 0.6, "VALUE_PRE_BB": 0.0}, p_aa)[0], 10)))
    cases.append(("BB 2.55: int(25.5) = 25 -> raise_by 15 (int truncates)", raised(dec({"VALUE_PRE_EQ": 0.6, "VALUE_PRE_BB": 2.55}, p_aa)[0], 15)))
    cases.append(("min_raise 25 floors a BB 3.0 raise (raise_by 20 -> 25)", raised(dec({"VALUE_PRE_EQ": 0.6}, mk("As Ad", others=((1000, 10, False),), pot=15, min_raise=25))[0], 25)))
    a, _ = dec({"VALUE_PRE_EQ": 0.6}, p_short)
    cases.append((f"stack 22 facing 10: capped by the stack after calling (12): {a!r}", raised(a, 12)))
    cases.append(("stack 12 (most 2): raise_by 2", raised(dec({"VALUE_PRE_EQ": 0.6}, mk("As Ad", stack=12, others=((1000, 10, False),), pot=15, min_raise=10))[0], 2)))
    cases.append(("stack 10 (most 0): cannot raise -> plain call", kind(dec({"VALUE_PRE_EQ": 0.6}, mk("As Ad", stack=10, others=((1000, 10, False),), pot=15, min_raise=10))[0]) == "call"))
    cases.append(("min_raise None -> big blind: BB 3.0 still raise_by 20", raised(dec({"VALUE_PRE_EQ": 0.6}, p_nomin)[0], 20)))
    a, mod = dec({"VALUE_PRE_EQ": 0.6}, p_bb)
    cases.append((f"big blind in a limped pot (to_call 0): raise TO 30 = raise_by 20 from cur 10: {a!r}", raised(a, 20) and mod._stats["value_pre"] == 1))
    a, mod = dec({"VALUE_PRE_EQ": 0.6}, p_72)
    cases.append((f"72o is below the threshold: ordinary min-raise 10, counted as open: {a!r}", raised(a, 10) and mod._stats["opens"] == 1 and mod._stats["value_pre"] == 0))
    a, mod = dec({"VALUE_PRE_EQ": ep}, p_aa)
    cases.append((f"tie: VALUE_PRE_EQ == equity fires (>=): {a!r}", raised(a, 20) and mod._stats["value_pre"] == 1))
    a, mod = dec({"VALUE_PRE_EQ": ep + 1e-9}, p_aa)
    cases.append((f"threshold 1e-9 above equity: min-raise: {a!r}", raised(a, 10) and mod._stats["value_pre"] == 0 and mod._stats["opens"] == 1))
    a, mod = dec({"VALUE_PRE_EQ": ep - 1e-9}, p_aa)
    cases.append((f"threshold 1e-9 below equity: fires: {a!r}", raised(a, 20) and mod._stats["value_pre"] == 1))
    a, mod = dec({"VALUE_PRE_EQ": 0.6}, p_opened)
    cases.append((f"somebody already raised to 30: not the unopened branch, plain call/fold rule as F: {a!r}", a == F.fn(p_opened) and mod._stats["value_pre"] == 0))
    a, mod = dec({"VALUE_PRE_EQ": 0.0}, p_allin)
    cases.append((f"nobody can call a raise: plain call: {a!r}", kind(a) == "call" and mod._stats["value_pre"] == 0))
    a, mod = dec({"VALUE_PRE_EQ": 0.0, "VALUE_PRE_BB": 2.5}, p_small)
    cases.append((f"bb 3: int(2.5*3) = 7 -> raise_by 4 (> min_raise 3): {a!r}", raised(a, 4)))
    a, mod = dec({"VALUE_PRE_EQ": 0.0, "VALUE_PRE_BB": 3.0}, p_small)
    cases.append((f"bb 3: TO 9 -> raise_by 6: {a!r}", raised(a, 6)))
    cases.append(("MINRAISE=False: the value raise still happens (evaluated before the MINRAISE branch)", raised(dec({"VALUE_PRE_EQ": 0.6, "MINRAISE": False}, p_aa)[0], 20)))
    cases.append(("MINRAISE=False and below the threshold: no raise (check/fold rule as F with MINRAISE off)", kind(dec({"VALUE_PRE_EQ": 0.6, "MINRAISE": False}, p_72)[0]) != "raise"))
    cases.append(("SHORT_BB=200 (own depth 100 bb, shove branch): AA still value-raises 20 (checked before SHORT_BB), 72o shoves",
                  raised(dec({"VALUE_PRE_EQ": 0.6, "SHORT_BB": 200.0}, p_aa)[0], 20) and raised(dec({"VALUE_PRE_EQ": 0.6, "SHORT_BB": 200.0}, p_72)[0], 990)))
    cases.append(("MINRAISE_EQ=0.999 (blocks AA's min-raise) does not block the value raise", raised(dec({"VALUE_PRE_EQ": 0.6, "MINRAISE_EQ": 0.999}, p_aa)[0], 20)))
    a, mod = dec({"VALUE_PRE_EQ": 0.6}, p_multi)
    e3 = eq_of(M, p_multi)
    cases.append((f"3 live opponents: AA equity {e3:.3f} >= 0.6 raises 20: {a!r}", e3 >= 0.6 and raised(a, 20)))
    # postflop: VALUE_PRE_EQ must never fire
    board = "Ad Ac 2h"
    v_big = mk("As Ah", board, others=((1000, 0, False),), pot=200, min_raise=10)
    a, mod = dec({"VALUE_PRE_EQ": 0.0}, v_big)
    cases.append((f"postflop (flop) unopened: VALUE_PRE_EQ=0 never fires, ordinary min-raise: {a!r}", raised(a, 10) and mod._stats["value_pre"] == 0 and mod._stats["opens"] == 1))
    for nb, bcards in (("turn", "Ad Ac 2h 9s"), ("river", "Ad Ac 2h 9s Kc")):
        a, mod = dec({"VALUE_PRE_EQ": 0.0}, mk("As Ah", bcards, others=((1000, 0, False),), pot=200, min_raise=10))
        cases.append((f"{nb}: VALUE_PRE_EQ=0 never fires: {a!r}", raised(a, 10) and mod._stats["value_pre"] == 0))
    unit("VALUE_PRE_EQ/VALUE_PRE_BB: preflop unopened raise TO int(BB*big blind): min-raise floor, stack cap, tie at the threshold, preflop only, before SHORT_BB/MINRAISE",
         cases, [p_aa, p_72, p_bb, p_short, p_nomin, p_opened, p_allin, p_small, p_multi])

    # ---- T2 VALUE2_EQ / VALUE2_FRAC (postflop, unopened), checked before VALUE_EQ
    v_small_pot = mk("As Ah", board, others=((1000, 0, False),), pot=8, min_raise=10)
    v_short = mk("As Ah", board, stack=60, others=((1000, 0, False),), pot=200, min_raise=10)
    v_weak = mk("7s 2d", "Ks Qh 9c", others=((1000, 0, False),), pot=200, min_raise=10)
    v_pre = mk("As Ad", others=((1000, 10, False),), pot=15, min_raise=10)
    v_cur = mk("As Ah", board, others=((1000, 10, False),), pot=210, min_raise=10)  # cur = 10 = big blind, still unopened
    v_cur_short = mk("As Ah", board, stack=60, others=((1000, 10, False),), pot=210, min_raise=10)  # most = 50
    v_opened = mk("As Ah", board, others=((1000, 50, False),), pot=150, min_raise=50)
    v_allin = mk("As Ah", board, others=((0, 0, False),), pot=200, min_raise=10)
    v_turn = mk("As Ah", "Ad Ac 2h 9s", others=((1000, 0, False),), pot=200, min_raise=10)
    v_river = mk("As Ah", "Ad Ac 2h 9s Kc", others=((1000, 0, False),), pot=200, min_raise=10)
    ev = eq_of(M, v_big)
    cases = [(f"quads equity {ev:.3f} >= 0.85", ev >= 0.85)]
    a, mod = dec({"VALUE2_EQ": 0.85}, v_big)
    cases.append((f"VALUE2_FRAC 1.0: pot bet int(1.0*200) = 200: {a!r}", raised(a, 200) and mod._stats["value2"] == 1 and mod._stats["opens"] == 0 and mod._stats["value_raise"] == 0))
    cases.append(("VALUE2_FRAC 0.5: 100", raised(dec({"VALUE2_EQ": 0.85, "VALUE2_FRAC": 0.5}, v_big)[0], 100)))
    cases.append(("VALUE2_FRAC 1.5: 300", raised(dec({"VALUE2_EQ": 0.85, "VALUE2_FRAC": 1.5}, v_big)[0], 300)))
    cases.append(("VALUE2_FRAC 0.333: int(66.6) = 66 (int truncates)", raised(dec({"VALUE2_EQ": 0.85, "VALUE2_FRAC": 0.333}, v_big)[0], 66)))
    cases.append(("tiny pot 8: max(min_raise 10, int(1.0*8)=8) = 10 (floor)", raised(dec({"VALUE2_EQ": 0.85}, v_small_pot)[0], 10)))
    cases.append(("min_raise 250 floors the pot bet 200 -> 250", raised(dec({"VALUE2_EQ": 0.85}, mk("As Ah", board, others=((1000, 0, False),), pot=200, min_raise=250))[0], 250)))
    a, _ = dec({"VALUE2_EQ": 0.85}, v_short)
    cases.append((f"stack 60: capped by the stack (200 -> 60): {a!r}", raised(a, 60)))
    a, _ = dec({"VALUE2_EQ": 0.85}, v_cur)
    cases.append((f"cur = big blind 10 (to_call 10): raise_to cur + max(10, 210) -> raise_by 210: {a!r}", raised(a, 210)))
    a, _ = dec({"VALUE2_EQ": 0.85}, v_cur_short)
    cases.append((f"... stack 60 and to_call 10: capped at 50: {a!r}", raised(a, 50)))
    a, mod = dec({"VALUE2_EQ": ev}, v_big)
    cases.append((f"tie: VALUE2_EQ == equity fires (>=): {a!r}", raised(a, 200) and mod._stats["value2"] == 1))
    a, mod = dec({"VALUE2_EQ": ev + 1e-9}, v_big)
    cases.append((f"threshold 1e-9 above equity: ordinary min-raise: {a!r}", raised(a, 10) and mod._stats["value2"] == 0 and mod._stats["opens"] == 1))
    a, mod = dec({"VALUE2_EQ": ev - 1e-9}, v_big)
    cases.append((f"threshold 1e-9 below equity: fires: {a!r}", raised(a, 200) and mod._stats["value2"] == 1))
    a, mod = dec({"VALUE_EQ": 0.7, "VALUE2_EQ": 0.85}, v_big)
    cases.append((f"both on, very strong hand: VALUE2 wins first (pot bet 200, VALUE_FRAC 0.75 would be 150): {a!r}", raised(a, 200) and mod._stats["value2"] == 1 and mod._stats["value_raise"] == 0))
    a, mod = dec({"VALUE_EQ": 0.7, "VALUE2_EQ": ev + 1e-9}, v_big)
    cases.append((f"both on, equity just below VALUE2_EQ: VALUE_EQ tier, 0.75*pot = 150: {a!r}", raised(a, 150) and mod._stats["value2"] == 0 and mod._stats["value_raise"] == 1))
    a, mod = dec({"VALUE_EQ": 0.7, "VALUE2_EQ": ev + 1e-9, "VALUE_FRAC": 0.5, "VALUE2_FRAC": 1.0}, v_big)
    cases.append((f"... VALUE_FRAC 0.5 -> 100: {a!r}", raised(a, 100)))
    a, mod = dec({"VALUE_EQ": 0.7, "VALUE2_EQ": 0.1}, v_weak)
    cases.append((f"72o on K Q 9 with VALUE2_EQ=0.1 (equity {eq_of(M, v_weak):.3f}): fires the pot bet 200 although weak -- the threshold is the only gate: {a!r}", raised(a, 200)))
    a, mod = dec({"VALUE2_EQ": 0.85}, v_weak)
    cases.append((f"weak hand below VALUE2_EQ: min-raise 10: {a!r}", raised(a, 10) and mod._stats["value2"] == 0))
    a, mod = dec({"VALUE2_EQ": 0.0}, v_pre)
    cases.append((f"preflop (street 0): VALUE2_EQ=0 never fires, ordinary min-raise: {a!r}", raised(a, 10) and mod._stats["value2"] == 0 and mod._stats["opens"] == 1))
    a, mod = dec({"VALUE2_EQ": 0.0}, v_opened)
    cases.append((f"facing a bet of 50 (not unopened): VALUE2 never fires, call as F: {a!r}", a == F.fn(v_opened) and mod._stats["value2"] == 0))
    a, mod = dec({"VALUE2_EQ": 0.0}, v_allin)
    cases.append((f"nobody can call a raise: check, no value2: {a!r}", kind(a) == "check" and mod._stats["value2"] == 0))
    cases.append(("turn and river fire too (street > 0)", raised(dec({"VALUE2_EQ": 0.85}, v_turn)[0], 200) and raised(dec({"VALUE2_EQ": 0.85}, v_river)[0], 200)))
    cases.append(("VALUE2 fires before the SHORT_BB branch (own depth 100 bb <= 200): pot bet 200, not a shove", raised(dec({"VALUE2_EQ": 0.85, "SHORT_BB": 200.0}, v_big)[0], 200)))
    a, mod = dec({"VALUE2_EQ": 0.85, "VALUE_PRE_EQ": 0.0}, v_big)
    cases.append((f"VALUE_PRE_EQ=0 and VALUE2_EQ together: postflop uses VALUE2 only: {a!r}", raised(a, 200) and mod._stats["value_pre"] == 0))
    a, mod = dec({"VALUE2_EQ": 0.85, "VALUE_PRE_EQ": 0.0}, p_aa)
    cases.append((f"... and preflop uses VALUE_PRE only (raise_by 20): {a!r}", raised(a, 20) and mod._stats["value2"] == 0 and mod._stats["value_pre"] == 1))
    unit("VALUE2_EQ/VALUE2_FRAC: postflop unopened raise to cur + max(min_raise, int(frac*pot)), capped by the stack, checked before VALUE_EQ", cases,
         [v_big, v_small_pot, v_short, v_weak, v_pre, v_cur, v_opened, v_allin, v_turn, v_river])

    # ---- T3 the plain F rule on every crafted state (all switches off)
    cases = []
    for nm, s in (("p_aa", p_aa), ("p_72", p_72), ("p_bb", p_bb), ("p_short", p_short), ("p_opened", p_opened), ("v_big", v_big), ("v_cur", v_cur), ("v_opened", v_opened), ("v_weak", v_weak)):
        cases.append((nm, F.fn(s) == O.fn(s) == N.fn(s)))
    unit("switches off reproduce F and OVN on all crafted states", cases)

    # -------------------------------------------------------------------------------------------- 5
    print("\n== 5. determinism across processes and hash seeds (all-switches-on configuration, 600 decisions + equities)")
    digests = {}
    for hs in ("0", "1", "4242"):
        env = dict(os.environ, PYTHONHASHSEED=hs, PYTHONDONTWRITEBYTECODE="1")
        r = subprocess.run([sys.executable, "-B", "-s", "-P", os.path.abspath(__file__), "--child"], env=env, capture_output=True, text=True, cwd=HARNESS)
        digests[hs] = r.stdout.strip()
        if r.returncode:
            print(r.stderr[-400:])
    check("600 decisions hash identically under PYTHONHASHSEED 0 / 1 / 4242", len(set(digests.values())) == 1 and all(len(d) == 64 for d in digests.values()), str(digests))

    # -------------------------------------------------------------------------------------------- 6
    print("\n== 6. latency of the slowest configuration (everything on), memo cleared before every decision (machine is loaded by another job)")
    slow = fresh(ALL_ON)
    lat = []
    for s in push_states(2000, 5):
        slow.module._EQ.clear()
        t = time.perf_counter(); slow.fn(s); lat.append(time.perf_counter() - t)
    print(f"  2,000 push-test states (ms): p50 {q(lat, .5) * 1e3:.2f} p99 {q(lat, .99) * 1e3:.1f} max {max(lat) * 1e3:.1f}")
    check("push-test states: p99 < 100 ms and max < 250 ms", q(lat, .99) * 1e3 < 100 and max(lat) * 1e3 < 250)
    rng = random.Random(6)
    worst = []
    for i in range(400):  # 8 live opponents; half facing a bet, half unopened (the value tiers then need equity too)
        deck = [E.Card(r, s) for r in E.Rank for s in E.Suit]
        rng.shuffle(deck)
        street = rng.choice([0, 3, 4, 5])
        me = E.MyPlayer(blind=None, chips_in_stack=rng.randint(50, 400), chips_bet=0, hole_cards={deck.pop(), deck.pop()})
        opps = [E.Player(chips_in_stack=rng.randint(50, 400), chips_bet=rng.choice([10, 20, 40]) if i % 2 else 0) for _ in range(8)]
        s = E.GameState(my_player=me, players=[me] + opps, chips_in_pot=sum(o.chips_bet for o in opps) + 30, community_cards={deck.pop() for _ in range(street)}, big_blind=10, small_blind=5)
        slow.module._EQ.clear()
        t = time.perf_counter(); slow.fn(s); worst.append(time.perf_counter() - t)
    print(f"  400 worst-case 9-seat spots (ms): p50 {q(worst, .5) * 1e3:.2f} p99 {q(worst, .99) * 1e3:.1f} max {max(worst) * 1e3:.1f}")
    check("9-seat worst cases: p99 < 100 ms and max < 250 ms", q(worst, .99) * 1e3 < 100 and max(worst) * 1e3 < 250)
    print(f"  (informational) guard firings {slow.module._guard_fired}, fallbacks {slow.module._fallbacks}")
    check("no fallback in the latency runs", slow.module._fallbacks == 0, f"fallbacks {slow.module._fallbacks}")

    # -------------------------------------------------------------------------------------------- 7
    print("\n== 7. the _stats counters")
    A, B, C = fresh(ALL_ON), fresh(ALL_ON), fresh(ALL_ON)
    C.module._stats = None  # a broken counter must not change or break any decision
    S6 = push_states(1500, 21) + edge_states(1500, 22)
    diffs = diffs_c = 0
    live = 0
    snaps = []
    for s in S6:
        a, b, c = A.fn(s), B.fn(s), C.fn(s)
        snaps.append(dict(A.module._stats))  # reading between calls
        A.module._stats.get("opens")
        diffs += a != b
        diffs_c += a != c
        live += A.module._view(s).n_live > 0
    st = A.module._stats
    check("counters exist and are plain ints (type is int, not bool)", set(st) == set(M._STAT_KEYS) and all(type(v) is int for v in st.values()), str(st))
    check("reading the counters between calls does not change decisions (vs an untouched twin)", diffs == 0, f"{diffs} differ")
    check("with _stats broken (None) the decisions are unchanged and no exception or fallback occurs", diffs_c == 0 and C.module._fallbacks == 0, f"{diffs_c} differ")
    main_keys = ("opens", "value_raise", "value_pre", "value2", "reraise", "checks", "calls", "folds_facing_bet")
    main_sum = sum(st[k] for k in main_keys)
    check("every decision with a live opponent fired exactly one main branch counter (no shove branch configured)", main_sum == live, f"{main_sum} vs {live} decisions")
    check("monotone counters; band folds <= folds; short band folds <= band folds; all branches seen incl. value_pre and value2",
          all(snaps[i][k] <= snaps[i + 1][k] for i in range(len(snaps) - 1) for k in st)
          and st["fold_in_band"] <= st["folds_facing_bet"] and st["fold_in_band_short"] <= st["fold_in_band"]
          and all(st[k] > 0 for k in ("opens", "value_raise", "value_pre", "value2", "reraise", "checks", "calls", "folds_facing_bet", "short_margin_applied", "open_gate_blocked", "fold_in_band", "fold_in_band_short")), str(st))
    A.module._stats.update(dict.fromkeys(A.module._stats, 0))
    s_live = next(s for s in S6 if A.module._view(s).n_live)
    check("an orchestrator reset (zeroing the dict values in place) works and counting resumes",
          all(v == 0 for v in A.module._stats.values()) and A.fn(s_live) == B.fn(s_live) and sum(A.module._stats[k] for k in main_keys) == 1)

    print(f"\n{checks} checks, {len(failures)} failed  ({time.perf_counter() - t_start:.0f} s)")
    for f in failures:
        print("FAILED:", f)
    return 1 if failures else 0


if __name__ == "__main__":
    if "--child" in sys.argv:
        child()
        sys.exit(0)
    sys.exit(main())
