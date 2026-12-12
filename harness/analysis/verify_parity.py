"""M1 behavioural parity: bots/m1_potodds.py (own evaluator) against the M0 bots/potodds_minraise.py (engine evaluator + hxlib).

Both are loaded the tournament way (module "myAI", unregistered) with _STRICT on, and shown IDENTICAL states:
  A. 3,000 states from the engine's own push-time generator (poker/internals/score.py:22-41): action must be equal.
  B. every decision the subject faces in real tournaments (EX13, seeds from block m1par): action AND the equity behind it must be
     equal; latency of each is timed on the same state.
  C. determinism: the same decisions in three subprocesses with PYTHONHASHSEED 0, 1 and 4242 hash to the same digest.
  D. action legality of every returned action (type, plain-int amount, no check facing a bet) for the defaults and for each
     strategy switch; the engine's own check_states (push-time test) with _STRICT on for each.
  E. the optional parts: exact-river equity against a 20,000-rollout estimate, range option sanity.
Deterministic. Run (stdout is the report):  ..\\poker-bot\\.venv\\Scripts\\python.exe -B -s -P analysis\\verify_parity.py
"""
import hashlib, json, os, random, statistics, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
from hx import loader, runner  # noqa: E402
from hx.engine import load_engine  # noqa: E402

cfg = json.load(open(os.path.join(HARNESS, "config.json"), encoding="utf-8"))
E = load_engine(cfg["engine_repo"])
OLD = loader.resolve("cand:potodds_minraise", cfg)
NEW = loader.resolve("cand:m1_potodds", cfg)
failures, checks = [], 0


def check(name, ok, detail=""):
    global checks
    checks += 1
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  -- {detail}" if detail else ""), flush=True)
    if not ok:
        failures.append(name)


def fresh(spec):
    ld = loader.load(E, spec, strict=True)
    assert ld.error is None, ld.error
    return ld


def describe(state):
    me = state.my_player
    return {"hole": sorted(map(repr, me.hole_cards))[:2], "board": len(state.community_cards), "stack": me.chips_in_stack, "bet": me.chips_bet,
            "others": [(p.chips_bet, p.chips_in_stack, p.has_folded) for p in state.players if p is not me], "pot": state.chips_in_pot, "bb": state.big_blind, "min_raise": state.min_raise}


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


def child(tag):
    """Subprocess entry: print a digest of the new bot's decisions on 600 sample states."""
    rng = random.Random(f"digest/{tag}")
    new = fresh(NEW)
    h = hashlib.sha256()
    for _ in range(600):
        s = E.score_mod.sample_state(rng)
        h.update(repr(new.fn(s)).encode())
    print(h.hexdigest())


def main():
    print(f"== loading: old = {OLD.id}, new = {NEW.id}  (module name 'myAI', unregistered, _STRICT on)")
    old, new = fresh(OLD), fresh(NEW)
    check("both modules loaded without registering 'myAI' in sys.modules", "myAI" not in sys.modules)
    check("they are different files with different content", OLD.sha256 != NEW.sha256 and OLD.path != NEW.path)

    # ---------------------------------------------------------------- A
    print("\n== A. engine push-time sample states: identical states, strict mode")
    rng = random.Random(0)
    n = diff = bad_old = bad_new = 0
    first = []
    for _ in range(3000):
        s = E.score_mod.sample_state(rng)
        a_old, a_new = old.fn(s), new.fn(s)
        n += 1
        bad_old += legal(s, a_old) is not None
        bad_new += legal(s, a_new) is not None
        if a_old != a_new:
            diff += 1
            if len(first) < 5:
                first.append((describe(s), repr(a_old), repr(a_new)))
    check(f"{n:,} states: the new bot returns the same Action as the old one", diff == 0, f"{diff} differ" + (f"; first {first[:2]}" if first else ""))
    check("every returned action is legal for the old bot and for the new bot", bad_old == 0 and bad_new == 0, f"old bad {bad_old}, new bad {bad_new}")
    check("no fallback and no guard firing in the new bot", new.module._fallbacks == 0 and new.module._guard_fired == 0, f"fallbacks {new.module._fallbacks}, guard {new.module._guard_fired}")

    print("\n== A2. the same, MINRAISE=False against the M0 potodds (the twin used inside the COMPETENT13_M1 field)")
    old2 = fresh(loader.resolve("cand:potodds", cfg))
    new2 = fresh(loader.resolve("cand:m1_potodds?MINRAISE=False", cfg))
    rng = random.Random(1)
    diff2 = bad2 = 0
    for _ in range(3000):
        s = E.score_mod.sample_state(rng)
        a_old, a_new = old2.fn(s), new2.fn(s)
        diff2 += a_old != a_new
        bad2 += legal(s, a_new) is not None
    check("3,000 states: m1_potodds?MINRAISE=False returns the same Action as the M0 potodds", diff2 == 0 and bad2 == 0, f"{diff2} differ, {bad2} illegal")

    # ---------------------------------------------------------------- B
    print("\n== B. every decision of the subject in real tournaments (EX13, block m1par): action AND equity")
    fd = runner.field_def(cfg, "EX13")
    bots = runner.field_bots(cfg, fd)
    tally = {"seen": 0, "diff_act": 0, "diff_eq": 0, "bad": 0, "guard": 0}
    lat_old, lat_new = [], []
    by_street = {0: 0, 3: 0, 4: 0, 5: 0}
    kinds = {}
    examples = []
    for k in range(40):
        ros = runner.derive_roster(fd, "m1par", k)
        names = runner.entrant_names(ros["order_specs"], {**bots, runner.SUBJECT: NEW})
        o, nw = fresh(OLD), fresh(NEW)
        o_hx = o.module.hxlib

        def shadow(state, o=o, nw=nw, o_hx=o_hx):
            t0 = time.perf_counter(); a_old = o.fn(state); t1 = time.perf_counter(); a_new = nw.fn(state); t2 = time.perf_counter()
            lat_old.append(t1 - t0); lat_new.append(t2 - t1)
            tally["seen"] += 1
            street = len(state.community_cards)
            by_street[street] = by_street.get(street, 0) + 1
            kinds[a_new.kind.value] = kinds.get(a_new.kind.value, 0) + 1
            tally["bad"] += legal(state, a_new) is not None
            if a_old != a_new:
                tally["diff_act"] += 1
                if len(examples) < 5:
                    examples.append((describe(state), repr(a_old), repr(a_new)))
            v = nw.module._view(state)
            trials = nw.module.TRIALS_PRE if v.street == 0 else nw.module.TRIALS_POST
            if v.n_live and o_hx.equity(v.hole, v.board, v.n_live, trials) != nw.module._equity(v.hole, v.board, v.n_live, trials):
                tally["diff_eq"] += 1
            return a_new

        ais = []
        for spec, name in zip(ros["order_specs"], names):
            if spec == runner.SUBJECT:
                ais.append((name, shadow))
            else:
                ld = loader.load(E, bots[spec], strict=True)
                ais.append((name, runner.wrap(E, ld, cfg, runner.Diag())))
        random.seed(f"EX13/m1par/{k}")
        tour = E.Tournament(ais=ais, rules=E.Rules(), seed=ros["seed"])
        tour.play()
        assert tour.is_over()
        tally["guard"] += nw.module._fallbacks + nw.module._guard_fired
    check(f"{tally['seen']:,} decisions in 40 tournaments: identical action every time", tally["diff_act"] == 0, f"{tally['diff_act']} differ" + (f"; first {examples[:2]}" if examples else ""))
    check("the equity behind each decision is bit-for-bit identical (same estimate from the old and the new evaluator)", tally["diff_eq"] == 0, f"{tally['diff_eq']} differ")
    check("every action in play is legal; no fallback and no guard firing", tally["bad"] == 0 and tally["guard"] == 0, f"bad {tally['bad']}, fallbacks+guard {tally['guard']}")
    print(f"  decisions by community cards: {by_street}; actions: {kinds}")
    lo, ln = sorted(lat_old), sorted(lat_new)

    def q(xs, p):
        return xs[min(len(xs) - 1, int(p * len(xs)))] * 1000

    print(f"  latency per decision (ms) old: p50 {q(lo, .5):.2f} p99 {q(lo, .99):.1f} max {lo[-1] * 1000:.1f} | new: p50 {q(ln, .5):.2f} p99 {q(ln, .99):.1f} max {ln[-1] * 1000:.1f}")
    check("new bot's p99 < 100 ms and max < 250 ms on these decisions (laptop, one process)", q(ln, .99) < 100 and ln[-1] * 1000 < 250)

    # ---------------------------------------------------------------- C
    print("\n== C. determinism across processes and hash seeds")
    digests = {}
    for hs in ("0", "1", "4242"):
        env = dict(os.environ, PYTHONHASHSEED=hs, PYTHONDONTWRITEBYTECODE="1")
        r = subprocess.run([sys.executable, "-B", "-s", "-P", os.path.abspath(__file__), "--child", "x"], env=env, capture_output=True, text=True, cwd=HARNESS)
        digests[hs] = r.stdout.strip()
        if r.returncode:
            print(r.stderr[-400:])
    check("600 decisions hash identically under PYTHONHASHSEED 0 / 1 / 4242", len(set(digests.values())) == 1 and all(len(d) == 64 for d in digests.values()), str(digests))
    a, b = fresh(NEW), fresh(NEW)
    rng1, rng2 = random.Random(5), random.Random(5)
    same = all(a.fn(E.score_mod.sample_state(rng1)) == b.fn(E.score_mod.sample_state(rng2)) for _ in range(500))
    check("two fresh loads of the new bot decide identically (no hidden global state)", same)

    # ---------------------------------------------------------------- D
    print("\n== D. every strategy switch: legality on 1,500 sample states, engine push-time test with _STRICT on")
    variants = [("defaults", {}), ("MARGIN=0.0", {"MARGIN": 0.0}), ("MARGIN=0.15", {"MARGIN": 0.15}), ("MINRAISE=False", {"MINRAISE": False}),
                ("MINRAISE_EQ=0.5", {"MINRAISE_EQ": 0.5}), ("TRIALS 100", {"TRIALS_PRE": 100, "TRIALS_POST": 100}), ("TRIALS 1000", {"TRIALS_PRE": 1000, "TRIALS_POST": 1000}),
                ("EXACT_RIVER", {"EXACT_RIVER": True}), ("SHORT_BB=12,EQ=0", {"SHORT_BB": 12.0, "SHORT_EQ": 0.0}), ("SHORT_BB=12,EQ=0.4", {"SHORT_BB": 12.0, "SHORT_EQ": 0.4}),
                ("RANGE_PCT=40", {"RANGE_PCT": 40.0}), ("RANGE_PCT=100", {"RANGE_PCT": 100.0})]
    for label, over in variants:
        ld = fresh(NEW)
        for k_, v_ in over.items():
            assert hasattr(ld.module, k_), k_
            setattr(ld.module, k_, v_)
        rng = random.Random(1)
        badn = 0
        for _ in range(1500):
            s = E.score_mod.sample_state(rng)
            badn += legal(s, ld.fn(s)) is not None
        fails = E.score_mod.check_states(ld.fn)
        check(f"{label}: legal on 1,500 states; check_states has {len(fails)} failures; fallbacks {ld.module._fallbacks}, guard {ld.module._guard_fired}",
              badn == 0 and not fails and ld.module._fallbacks == 0 and ld.module._guard_fired == 0, str(fails[:1]))

    # ---------------------------------------------------------------- E
    print("\n== E. optional parts")
    M = fresh(NEW).module
    M.MAX_TRIALS = 20000  # the bot caps rollouts at MAX_TRIALS=3000; lift the cap so the 20,000-rollout reference really has 20,000
    rng = random.Random(3)
    errs = []
    for _ in range(60):
        deck = rng.sample(range(52), 7)
        hole, board = sorted(deck[:2]), sorted(deck[2:7])
        M.EXACT_RIVER = True
        exact = M._equity(hole, board, 1, 300)
        M.EXACT_RIVER = False
        mc = M._equity(hole, board, 1, 20000)
        errs.append(abs(exact - mc))
    check("exact river equity is within 0.015 of a 20,000-rollout estimate on 60 random river spots", max(errs) < 0.015, f"max |diff| {max(errs):.4f}, mean {statistics.fmean(errs):.4f}")
    M.RANGE_PCT = 100.0
    ranged_all = M._equity([8 * 4, 8 * 4 + 1], [], 1, 2000, 1)  # pair of tens preflop, every hand allowed
    M.RANGE_PCT = 0.0
    random_eq = M._equity([8 * 4, 8 * 4 + 1], [], 1, 2000, 0)
    check("RANGE_PCT=100 matches the random-hand equity (pair of tens, 2000 rollouts)", abs(ranged_all - random_eq) < 0.05, f"ranged {ranged_all:.3f} vs random {random_eq:.3f}")
    M.RANGE_PCT = 10.0
    tight = M._equity([8 * 4, 8 * 4 + 1], [], 1, 2000, 1)
    weak = M._equity([0 * 4, 5 * 4 + 1], [], 1, 2000, 1)  # 2-7 offsuit
    M.RANGE_PCT = 0.0
    check("against the top 10% of hands a pair of tens is clearly worse off than against random hands, and 7-2o is worse still", tight < random_eq - 0.1 and weak < tight, f"TT {tight:.3f}, 72o {weak:.3f}, TT vs random {random_eq:.3f}")
    print(f"\n{checks} checks, {len(failures)} failed")
    for f in failures:
        print("FAILED:", f)
    return 1 if failures else 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--child":
        child(sys.argv[2])
        sys.exit(0)
    sys.exit(main())
