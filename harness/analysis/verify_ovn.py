"""Verification of bots/ovn_potodds.py: the F policy (m1_potodds?MARGIN=0.15) plus the OVN switches, all off by default.

  1. DEFAULT PARITY: default ovn_potodds against F: identical Action AND bit-identical equity on the 1,000 push-test states of seed 0, 9,000
     of seed 1, 20,000 wide edge states, and every decision of 20 EX13 tournaments (shadow technique, block ovnpar); zero fallbacks/guard.
  2. EACH SWITCH ON, one setting at a time: legality, contract, zero fallbacks/guard, engine check_states with _STRICT on.
  3. UNIT TESTS on crafted states: every switch does what its spec says; switches off reproduce F on the same states.
  4. DETERMINISM under PYTHONHASHSEED 0/1/4242 (subprocesses).
  5. LATENCY of the slowest configuration (everything on), memo cleared.
  6. The _stats counters: plain ints, consistent, and unable to change a decision.
Deterministic. One process (plus 3 short determinism children). Stdout is the report; exit status 1 if any check fails.
Run:  ..\\poker-bot\\.venv\\Scripts\\python.exe -B -s -P analysis\\verify_ovn.py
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
O_SPEC = "cand:ovn_potodds"
O_PATH = os.path.join(HARNESS, "bots", "ovn_potodds.py")
failures, checks = [], 0
ALL_ON = "cand:ovn_potodds?MARGIN=0.05,MARGIN_MULT=0.5,MINRAISE_REL=1.0,VALUE_EQ=0.7,RERAISE_EQ=0.85,MARGIN_SHORT=0.25"  # the slowest: equity needed everywhere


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


def contract(state, action, unopened_only=True):
    """A raise never asks for more than the stack after calling and only when somebody can call it; with unopened_only (no VALUE/RERAISE
    switch on) it also happens only when nobody bet above the big blind."""
    if action.kind is not E.Action.Kind.RAISE:
        return None
    me = state.my_player
    cur = max(p.chips_bet for p in state.players)
    most = me.chips_in_stack - max(0, cur - me.chips_bet)
    if not 1 <= action.amount <= most:
        return f"raise {action.amount} outside 1..{most}"
    if not any(p.chips_in_stack > 0 for p in state.players if p is not me and not p.has_folded):
        return "raise although nobody left can call"
    if unopened_only and cur > state.big_blind:
        return "raise although somebody already bet above the big blind"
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
    rng = random.Random("digest/ovn")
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
    F, O = fresh(F_SPEC), fresh(O_SPEC)
    R, M = F.module, O.module
    check("both modules loaded (names 'myAI', unregistered, _STRICT on)", "myAI" not in sys.modules and R._STRICT and M._STRICT)
    check("harness lint finds nothing in bots/ovn_potodds.py", loader.lint(O_PATH) == [], str(loader.lint(O_PATH)))
    tree = ast.parse(open(O_PATH, encoding="ascii").read())
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.add(node.module)
    check("imports are exactly random, time, poker.action, poker.card; the file is ASCII", imports == {"random", "time", "poker.action", "poker.card"}, str(sorted(imports)))
    defaults = dict(MARGIN=0.15, MARGIN_MULT=0.0, MINRAISE_REL=None, VALUE_EQ=None, VALUE_FRAC=0.75, RERAISE_EQ=None, RERAISE_FRAC=0.75, MARGIN_SHORT=None, SHORT_M=10.0,
                    MINRAISE=True, MINRAISE_EQ=None, EXACT_RIVER=False, SHORT_BB=0.0, SHORT_EQ=0.0, RANGE_PCT=0.0, TRIALS_PRE=300, TRIALS_POST=300, BUDGET_S=0.2)
    check("defaults: MARGIN=0.15 and every new switch off", all(getattr(M, k) == v and type(getattr(M, k)) is type(v) for k, v in defaults.items()), str({k: getattr(M, k) for k in defaults if getattr(M, k) != defaults[k]}))

    # -------------------------------------------------------------------------------------------- 1
    print("\n== 1. default parity against F (cand:m1_potodds?MARGIN=0.15): Action AND equity, strict")
    first = []

    def compare(label, states):
        n = diff = eqd = bad = 0
        kinds = collections.Counter()
        for s in states:
            a_f, a_o = R.myAI(s), M.myAI(s)
            n += 1
            kinds[kind(a_o)] += 1
            if a_f != a_o:
                diff += 1
                if len(first) < 4:
                    first.append((label, describe(s), repr(a_f), repr(a_o)))
            eqd += eq_of(R, s) != eq_of(M, s)
            bad += legal(s, a_o) is not None
        check(f"{label}: {n:,} states, identical Action ({diff} differ), bit-identical equity ({eqd} differ), legal ({bad} not)", diff == eqd == bad == 0,
              str(dict(kinds)) + (f"; first {first[:2]}" if first else ""))

    t0 = time.perf_counter()
    compare("push-test states, seed 0 (the 1,000 of check_states)", push_states(1000, 0))
    compare("push-test states, seed 1", push_states(9000, 1))
    compare("wide edge states, seed 2", edge_states(20000, 2))
    check("zero fallbacks and zero guard firings in F and in the default OVN", R._fallbacks == R._guard_fired == M._fallbacks == M._guard_fired == 0, f"{time.perf_counter() - t0:.0f} s")

    print("\n  -- every decision of the subject in 20 EX13 tournaments (block ovnpar), shadowing F with default OVN")
    fd = runner.field_def(cfg, "EX13")
    bots = runner.field_bots(cfg, fd)
    ovn_spec = loader.resolve(O_SPEC, cfg)
    tally = collections.Counter()
    ex = []
    t0 = time.perf_counter()
    for k in range(20):
        ros = runner.derive_roster(fd, "ovnpar", k)
        names = runner.entrant_names(ros["order_specs"], {**bots, runner.SUBJECT: ovn_spec})
        f_ld, o_ld = fresh(F_SPEC), fresh(O_SPEC)

        def shadow(state, f_ld=f_ld, o_ld=o_ld):
            a_f = f_ld.fn(state)
            a_o = o_ld.fn(state)
            tally["seen"] += 1
            if a_f != a_o:
                tally["diff_act"] += 1
                if len(ex) < 3:
                    ex.append((describe(state), repr(a_f), repr(a_o)))
            tally["diff_eq"] += eq_of(f_ld.module, state) != eq_of(o_ld.module, state)
            tally["bad"] += legal(state, a_o) is not None
            return a_o

        ais = []
        for spec, name in zip(ros["order_specs"], names):
            if spec == runner.SUBJECT:
                ais.append((name, shadow))
            else:
                ld = loader.load(E, bots[spec], strict=True)
                ais.append((name, runner.wrap(E, ld, cfg, runner.Diag())))
        random.seed(f"EX13/ovnpar/{k}")
        tour = E.Tournament(ais=ais, rules=E.Rules(), seed=ros["seed"])
        tour.play()
        assert tour.is_over()
        tally["fallback+guard"] += f_ld.module._fallbacks + f_ld.module._guard_fired + o_ld.module._fallbacks + o_ld.module._guard_fired
    check(f"{tally['seen']:,} decisions in 20 EX13 tournaments: identical Action ({tally['diff_act']} differ), bit-identical equity ({tally['diff_eq']} differ)",
          tally["diff_act"] == 0 and tally["diff_eq"] == 0, f"{time.perf_counter() - t0:.0f} s" + (f"; first {ex}" if ex else ""))
    check("every in-play action legal; zero fallbacks and zero guard firings", tally["bad"] == 0 and tally["fallback+guard"] == 0, str(dict(tally)))

    # -------------------------------------------------------------------------------------------- 2
    print("\n== 2. each switch on, one setting at a time: 3,000 push-test + 5,000 wide edge states, then check_states with _STRICT on")
    S = push_states(3000, 11) + edge_states(5000, 12)
    f_actions = [R.myAI(s) for s in S]
    shared_eq = {}  # filled by the first switch run (the OVN code itself), not by F
    settings = ["MARGIN=0.2", "MARGIN=0.25", "MARGIN=0.05,MARGIN_MULT=0.5", "MARGIN=0.0,MARGIN_MULT=0.375", "MINRAISE_EQ=0.4", "MINRAISE_EQ=0.3", "MINRAISE_REL=1.0", "MINRAISE_REL=1.1",
                "VALUE_EQ=0.7", "VALUE_EQ=0.8,VALUE_FRAC=0.5", "VALUE_EQ=0.7,RERAISE_EQ=0.85", "RERAISE_EQ=0.9,RERAISE_FRAC=1.5", "MARGIN_SHORT=0.05", "MARGIN_SHORT=0.25"]
    for st in settings:
        t0 = time.perf_counter()
        ld = fresh(f"{O_SPEC}?{st}")
        mod = ld.module
        mod._EQ = shared_eq  # equity is a pure function of its key and no switch touches it (section 1 proves that), so the 14 runs share one memo
        loose = "VALUE_EQ" in st or "RERAISE_EQ" in st
        n_bad = n_ctr = n_diff = 0
        first_bad = None
        for s, a_f in zip(S, f_actions):
            a = ld.fn(s)
            n_diff += a != a_f
            lg = legal(s, a)
            ct = contract(s, a, unopened_only=not loose)
            if lg or ct:
                n_bad += 1
                first_bad = first_bad or (lg or ct, describe(s), repr(a))
        fails = E.score_mod.check_states(ld.fn)
        fired = {k: v for k, v in mod._stats.items() if v}
        check(f"{st}: {len(S):,} states legal+contract ({n_bad} violations), check_states {len(fails)} failures, fallbacks {mod._fallbacks}, guard {mod._guard_fired}",
              n_bad == 0 and not fails and mod._fallbacks == 0 and mod._guard_fired == 0, str(first_bad or fails[:1]))
        check(f"{st}: the switch is live (differs from F on {n_diff} of {len(S):,} states)", n_diff > 0, f"{time.perf_counter() - t0:.0f} s; fired {fired}")

    # -------------------------------------------------------------------------------------------- 3
    print("\n== 3. unit tests on crafted states")

    def dec(over, state):
        """Decision of a fresh OVN with the given constants overridden (setattr on its own private module copy)."""
        ld = fresh(O_SPEC)
        for k_, v_ in over.items():
            assert hasattr(ld.module, k_), k_
            setattr(ld.module, k_, v_)
        return ld.fn(state), ld.module

    def same_as_f(state):
        return F.fn(state) == O.fn(state) and eq_of(R, state) == eq_of(M, state)

    def unit(name, cases, states=()):
        """cases: list of (description, ok). states: crafted states on which default OVN must equal F (switches off reproduce F)."""
        bad = [d for d, ok in cases if not ok]
        off = [i for i, s in enumerate(states) if not same_as_f(s)]
        check(f"{name}" + (f" (+ default OVN == F on {len(states)} states)" if states else ""), not bad and not off, "; ".join(bad) + (f"; differs from F on states {off}" if off else ""))

    # T1 MARGIN_MULT arithmetic: facing a bet of 40 into a pot of 100 (pay 40, need 40/140), AK vs one random hand, bettor above the blind
    s1 = mk("As Kd", others=((1000, 40, False),), pot=100, min_raise=40)
    e1 = eq_of(M, s1)
    need1 = 40 / 140
    cases = []
    for mult in (0.0, 0.5, 1.0):
        for m0 in (0.0, 0.05, 0.15):
            thr = need1 * (1 + mult) + m0
            call_exp = e1 >= thr
            a, _ = dec({"MARGIN": m0, "MARGIN_MULT": mult}, s1)
            cases.append((f"mult {mult} m {m0}: threshold {thr:.4f} vs equity {e1:.4f}", (kind(a) == "call") == call_exp))
    m_hi = e1 - need1 * 1.5 + 1e-9  # threshold just ABOVE the equity -> fold
    m_lo = e1 - need1 * 1.5 - 1e-9  # just below -> call
    cases.append(("threshold 1e-9 above equity folds", kind(dec({"MARGIN": m_hi, "MARGIN_MULT": 0.5}, s1)[0]) == "fold"))
    cases.append(("threshold 1e-9 below equity calls", kind(dec({"MARGIN": m_lo, "MARGIN_MULT": 0.5}, s1)[0]) == "call"))
    cases.append(("MARGIN_MULT=0.375 with MARGIN=0 is the 'multiplicative' rule: need*1.375", kind(dec({"MARGIN": e1 - need1 * 1.375 - 1e-9, "MARGIN_MULT": 0.375}, s1)[0]) == "call"))
    unit("MARGIN_MULT: call iff equity >= need*(1+MARGIN_MULT)+margin, tested on both sides of the threshold", cases, [s1])

    # T2 MINRAISE_REL: unopened pot (cur == bb), heads-up
    opened_72 = mk("7s 2d", others=((1000, 10, False),), pot=15, min_raise=10)  # facing the blind with a dead 5 in the pot
    opened_aa = mk("As Ad", others=((1000, 10, False),), pot=15, min_raise=10)
    free_72 = mk("7s 2d", bet=10, others=((1000, 10, False),), pot=20, min_raise=10)  # big blind, limped pot: check is free
    e72, eaa = eq_of(M, opened_72), eq_of(M, opened_aa)
    cases = [(f"72o heads-up equity {e72:.3f}*2 < 1.0 < AA {eaa:.3f}*2", e72 * 2 < 1.0 < eaa * 2)]
    a72, _ = dec({"MINRAISE_REL": 1.0}, opened_72)
    cases.append((f"REL=1.0 suppresses 72o's min-raise and folds (pot odds: need 0.4+0.15 > {e72:.3f}): {a72!r}", kind(a72) == "fold"))
    aaa, mod = dec({"MINRAISE_REL": 1.0}, opened_aa)
    cases.append((f"REL=1.0 keeps AA's min-raise: {aaa!r}", kind(aaa) == "raise" and aaa.amount == 10 and mod._stats["opens"] == 1))
    a_off, _ = dec({}, opened_72)
    cases.append((f"REL off: 72o min-raises as in F: {a_off!r}", kind(a_off) == "raise" and a_off.amount == 10))
    a_free, mod = dec({"MINRAISE_REL": 1.0}, free_72)
    cases.append((f"gate failed with a free check: 72o checks: {a_free!r}", kind(a_free) == "check" and mod._stats["open_gate_blocked"] == 1 and mod._stats["checks"] == 1))
    a_free_off, _ = dec({}, free_72)
    cases.append((f"... and raises with the gate off: {a_free_off!r}", kind(a_free_off) == "raise"))
    cases.append(("REL=2*0.5 boundary: AA passes REL = 2*equity - 1e-9, fails 2*equity + 1e-9",
                  kind(dec({"MINRAISE_REL": eaa * 2 - 1e-9}, opened_aa)[0]) == "raise" and kind(dec({"MINRAISE_REL": eaa * 2 + 1e-9}, opened_aa)[0]) != "raise"))
    three = mk("As Ad", others=((1000, 10, False), (1000, 10, False), (1000, 0, False)), pot=25, min_raise=10)
    e3 = eq_of(M, three)
    cases.append((f"3 live: AA equity {e3:.3f}*4 = {e3 * 4:.2f} compared with REL using n_live+1 = 4", kind(dec({"MINRAISE_REL": e3 * 4 - 1e-9}, three)[0]) == "raise" and kind(dec({"MINRAISE_REL": e3 * 4 + 1e-9}, three)[0]) != "raise"))
    both_blocked_by_eq = dec({"MINRAISE_REL": 1.0, "MINRAISE_EQ": 0.999}, opened_aa)[0]
    both_blocked_by_rel = dec({"MINRAISE_REL": 9.0, "MINRAISE_EQ": 0.1}, opened_aa)[0]
    both_pass = dec({"MINRAISE_REL": 1.0, "MINRAISE_EQ": 0.5}, opened_aa)[0]
    cases.append(("MINRAISE_EQ and MINRAISE_REL combine (either failing blocks the open, both passing opens)",
                  kind(both_blocked_by_eq) != "raise" and kind(both_blocked_by_rel) != "raise" and kind(both_pass) == "raise"))
    unit("MINRAISE_REL: equity*(n_live+1) gate on the min-raise, falls through to check-if-free else pot-odds", cases, [opened_72, opened_aa, free_72, three])

    # T3 VALUE_EQ / VALUE_FRAC (postflop, unopened)
    board = "Ad Ac 2h"
    v_big = mk("As Ah", board, others=((1000, 0, False),), pot=200, min_raise=10)
    v_small_pot = mk("As Ah", board, others=((1000, 0, False),), pot=8, min_raise=10)
    v_short = mk("As Ah", board, stack=60, others=((1000, 0, False),), pot=200, min_raise=10)
    v_weak = mk("7s 2d", "Ks Qh 9c", others=((1000, 0, False),), pot=200, min_raise=10)
    v_pre = mk("As Ad", others=((1000, 10, False),), pot=15, min_raise=10)
    ev = eq_of(M, v_big)
    cases = [(f"quads equity {ev:.3f} >= 0.8", ev >= 0.8)]
    a, mod = dec({"VALUE_EQ": 0.7}, v_big)
    cases.append((f"VALUE_FRAC 0.75: raise int(0.75*200)=150: {a!r}", kind(a) == "raise" and a.amount == 150 and mod._stats["value_raise"] == 1 and mod._stats["opens"] == 0))
    a, _ = dec({"VALUE_EQ": 0.7, "VALUE_FRAC": 0.5}, v_big)
    cases.append((f"VALUE_FRAC 0.5: 100: {a!r}", kind(a) == "raise" and a.amount == 100))
    a, _ = dec({"VALUE_EQ": 0.7}, v_small_pot)
    cases.append((f"tiny pot: max(min_raise 10, int(0.75*8)=6) = 10: {a!r}", kind(a) == "raise" and a.amount == 10))
    a, _ = dec({"VALUE_EQ": 0.7}, v_short)
    cases.append((f"stack 60: capped by the stack (150 -> 60): {a!r}", kind(a) == "raise" and a.amount == 60))
    a, _ = dec({"VALUE_EQ": ev + 1e-9}, v_big)
    cases.append((f"equity below VALUE_EQ: ordinary min-raise: {a!r}", kind(a) == "raise" and a.amount == 10))
    a, _ = dec({"VALUE_EQ": ev - 1e-9}, v_big)
    cases.append((f"equity at/above VALUE_EQ: value raise: {a!r}", kind(a) == "raise" and a.amount == 150))
    a, _ = dec({"VALUE_EQ": 0.7}, v_weak)
    cases.append((f"weak hand (72o on K Q 9) does not value raise, min-raises: {a!r}", kind(a) == "raise" and a.amount == 10))
    a, _ = dec({"VALUE_EQ": 0.1}, v_pre)
    cases.append((f"preflop never value raises (street 0), min-raise as F: {a!r}", kind(a) == "raise" and a.amount == 10))
    a, _ = dec({"VALUE_EQ": 0.7, "SHORT_BB": 12.0}, v_big)
    cases.append((f"checked before the SHORT_BB branch: value raise 150 even with SHORT_BB=12 (own depth 100 bb): {a!r}", kind(a) == "raise" and a.amount == 150))
    unit("VALUE_EQ/VALUE_FRAC: postflop unopened raise to cur + max(min_raise, int(frac*pot)), capped by the stack", cases, [v_big, v_small_pot, v_short, v_weak, v_pre])

    # T4 RERAISE_EQ / RERAISE_FRAC (facing a bet)
    r_big = mk("As Ah", board, others=((1000, 50, False),), pot=150, min_raise=50)
    r_weak = mk("7s 2d", "Ks Qh 9c", others=((1000, 50, False),), pot=150, min_raise=50)
    r_allin = mk("As Ah", board, others=((0, 50, False),), pot=150, min_raise=50)
    r_short = mk("As Ah", board, stack=120, others=((1000, 50, False),), pot=150, min_raise=50)
    r_tiny = mk("As Ah", board, others=((1000, 15, False),), pot=30, min_raise=50)
    er = eq_of(M, r_big)
    cases = [(f"quads equity {er:.3f} >= 0.9", er >= 0.9)]
    a, mod = dec({"RERAISE_EQ": 0.85}, r_big)
    cases.append((f"RERAISE_FRAC 0.75: int(0.75*(150+50))=150: {a!r}", kind(a) == "raise" and a.amount == 150 and mod._stats["reraise"] == 1))
    a, _ = dec({"RERAISE_EQ": 0.85, "RERAISE_FRAC": 1.5}, r_big)
    cases.append((f"RERAISE_FRAC 1.5: 300: {a!r}", kind(a) == "raise" and a.amount == 300))
    a, _ = dec({"RERAISE_EQ": 0.85}, r_short)
    cases.append((f"stack 120 facing 50: capped at the stack after calling (70): {a!r}", kind(a) == "raise" and a.amount == 70))
    a, _ = dec({"RERAISE_EQ": 0.85}, r_tiny)
    cases.append((f"bet 15 into 30, min_raise 50: max(min_raise 50, int(0.75*45)=33) = 50: {a!r}", kind(a) == "raise" and a.amount == 50))
    a, mod = dec({"RERAISE_EQ": 0.85}, r_allin)
    cases.append((f"opponent all-in (nobody can call a raise): plain call: {a!r}", kind(a) == "call" and mod._stats["reraise"] == 0))
    a, _ = dec({"RERAISE_EQ": 0.85}, r_weak)
    cases.append((f"weak hand: normal fold, no reraise: {a!r}", kind(a) == "fold"))
    a, _ = dec({"RERAISE_EQ": er + 1e-9}, r_big)
    cases.append((f"equity just below RERAISE_EQ: calls: {a!r}", kind(a) == "call"))
    a, _ = dec({}, r_big)
    cases.append((f"RERAISE off: calls: {a!r}", kind(a) == "call"))
    unit("RERAISE_EQ/RERAISE_FRAC: facing a bet, raise to cur + max(min_raise, int(frac*(pot+pay))), else the call/fold rule", cases, [r_big, r_weak, r_allin, r_short, r_tiny])

    # T5 MARGIN_SHORT / SHORT_M with antes: 6 players (4 folded, one live bettor), sb 5, bb 10, ante 5 -> denominator 5+10+6*5 = 45
    def short_state(stack, ante):
        return mk("As Kd", stack=stack, others=((500, 40, False), (500, 0, True), (500, 0, True), (500, 0, True), (500, 0, True)), pot=100, bb=10, sb=5, ante=ante, min_raise=40)

    s_m10, s_m10_01, s_noante = short_state(450, 5), short_state(451, 5), short_state(450, 0)
    es = eq_of(M, s_m10)
    ns = 40 / 140
    m_fold, m_call = es - ns + 0.05, es - ns - 0.05  # MARGIN folds, MARGIN_SHORT calls
    cases = [(f"M of the three states {M._mratio(s_m10, M._view(s_m10)):.4f} / {M._mratio(s_m10_01, M._view(s_m10_01)):.4f} / {M._mratio(s_noante, M._view(s_noante)):.4f}",
              M._mratio(s_m10, M._view(s_m10)) == 10.0 and M._mratio(s_m10_01, M._view(s_m10_01)) > 10.0 and M._mratio(s_noante, M._view(s_noante)) == 30.0)]
    a, mod = dec({"MARGIN": m_fold, "MARGIN_SHORT": m_call}, s_m10)
    cases.append((f"M = 10.0 (uses antes and all 6 listed players): short margin applies -> call: {a!r}", kind(a) == "call" and mod._stats["short_margin_applied"] == 1))
    a, mod = dec({"MARGIN": m_fold, "MARGIN_SHORT": m_call}, s_m10_01)
    cases.append((f"M just over 10: normal margin -> fold: {a!r}", kind(a) == "fold" and mod._stats["short_margin_applied"] == 0))
    a, _ = dec({"MARGIN": m_fold, "MARGIN_SHORT": m_call}, s_noante)
    cases.append((f"the same stack with no ante is M = 30: normal margin -> fold: {a!r}", kind(a) == "fold"))
    a, _ = dec({"MARGIN": m_fold, "MARGIN_SHORT": m_call, "SHORT_M": 30.0}, s_noante)
    cases.append((f"SHORT_M=30 makes M = 30 short: call: {a!r}", kind(a) == "call"))
    a, _ = dec({"MARGIN": m_call, "MARGIN_SHORT": m_fold}, s_m10)
    cases.append((f"MARGIN_SHORT larger than MARGIN makes the short stack fold: {a!r}", kind(a) == "fold"))
    a, mod = dec({"MARGIN": m_fold}, s_m10)
    cases.append((f"MARGIN_SHORT None: nothing applied, fold at the normal margin, fold_in_band and fold_in_band_short counted: {a!r}",
                  kind(a) == "fold" and mod._stats["fold_in_band"] == 1 and mod._stats["fold_in_band_short"] == 1 and mod._stats["short_margin_applied"] == 0))
    z = mk("As Kd", stack=50, others=((500, 0, False),), pot=0, bb=0, sb=0, ante=0)
    cases.append(("zero denominator (sb = bb = ante = 0) falls back to the big blind (1 when it is 0): M = 50/1", M._mratio(z, M._view(z)) == 50.0))
    z2 = mk("As Kd", stack=50, bet=4, others=((500, 0, False),), pot=4, bb=10, sb=0, ante=0)
    cases.append(("bet counts toward M: (50+4)/10 = 5.4", abs(M._mratio(z2, M._view(z2)) - 5.4) < 1e-12))
    unit("MARGIN_SHORT/SHORT_M: M = (stack+bet)/(sb+bb+players*ante); at M <= SHORT_M the short margin replaces MARGIN", cases, [s_m10, s_m10_01, s_noante, z, z2])

    # T6 the plain F rule (everything off) on the crafted spots, MARGIN 0.15 is the default
    cases = []
    for nm, s in (("s1", s1), ("opened_72", opened_72), ("opened_aa", opened_aa), ("free_72", free_72), ("v_big", v_big), ("r_big", r_big), ("r_weak", r_weak), ("s_m10", s_m10)):
        cases.append((nm, F.fn(s) == O.fn(s)))
    unit("switches off reproduce F on all crafted states", cases)

    # -------------------------------------------------------------------------------------------- 4
    print("\n== 4. determinism across processes and hash seeds (all-switches-on configuration, 600 decisions + equities)")
    digests = {}
    for hs in ("0", "1", "4242"):
        env = dict(os.environ, PYTHONHASHSEED=hs, PYTHONDONTWRITEBYTECODE="1")
        r = subprocess.run([sys.executable, "-B", "-s", "-P", os.path.abspath(__file__), "--child"], env=env, capture_output=True, text=True, cwd=HARNESS)
        digests[hs] = r.stdout.strip()
        if r.returncode:
            print(r.stderr[-400:])
    check("600 decisions hash identically under PYTHONHASHSEED 0 / 1 / 4242", len(set(digests.values())) == 1 and all(len(d) == 64 for d in digests.values()), str(digests))

    # -------------------------------------------------------------------------------------------- 5
    print("\n== 5. latency of the slowest configuration (everything on), memo cleared before every decision")
    slow = fresh(ALL_ON)
    lat = []
    for s in push_states(2000, 5):
        slow.module._EQ.clear()
        t = time.perf_counter(); slow.fn(s); lat.append(time.perf_counter() - t)
    print(f"  2,000 push-test states (ms): p50 {q(lat, .5) * 1e3:.2f} p99 {q(lat, .99) * 1e3:.1f} max {max(lat) * 1e3:.1f}")
    check("push-test states: p99 < 100 ms and max < 250 ms", q(lat, .99) * 1e3 < 100 and max(lat) * 1e3 < 250)
    rng = random.Random(6)
    worst = []
    for i in range(400):  # 8 live opponents; half facing a bet, half unopened (VALUE_EQ and MINRAISE_REL then need equity too)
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
    check("no guard firing and no fallback in the latency runs", slow.module._guard_fired == 0 and slow.module._fallbacks == 0, f"guard {slow.module._guard_fired}, fallbacks {slow.module._fallbacks}")

    # -------------------------------------------------------------------------------------------- 6
    print("\n== 6. the _stats counters")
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
    main_sum = sum(st[k] for k in ("opens", "value_raise", "reraise", "checks", "calls", "folds_facing_bet"))
    check("every decision with a live opponent fired exactly one main branch counter (no shove branch configured)", main_sum == live, f"{main_sum} vs {live} decisions")
    check("monotone counters; band folds <= folds; short band folds <= band folds; all branches seen", all(snaps[i][k] <= snaps[i + 1][k] for i in range(len(snaps) - 1) for k in st)
          and st["fold_in_band"] <= st["folds_facing_bet"] and st["fold_in_band_short"] <= st["fold_in_band"] and all(st[k] > 0 for k in ("opens", "value_raise", "reraise", "checks", "calls", "folds_facing_bet", "short_margin_applied", "open_gate_blocked", "fold_in_band", "fold_in_band_short")), str(st))
    A.module._stats.update(dict.fromkeys(A.module._stats, 0))
    s_live = next(s for s in S6 if A.module._view(s).n_live)
    check("an orchestrator reset (zeroing the dict values in place) works and counting resumes", all(v == 0 for v in A.module._stats.values()) and A.fn(s_live) == B.fn(s_live) and sum(A.module._stats[k] for k in ("opens", "value_raise", "reraise", "checks", "calls", "folds_facing_bet")) == 1)

    print(f"\n{checks} checks, {len(failures)} failed  ({time.perf_counter() - t_start:.0f} s)")
    for f in failures:
        print("FAILED:", f)
    return 1 if failures else 0


if __name__ == "__main__":
    if "--child" in sys.argv:
        child()
        sys.exit(0)
    sys.exit(main())
