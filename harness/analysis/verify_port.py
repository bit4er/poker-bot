"""Port verification: submission_candidate/myAI.py (the standalone F candidate) against the engine's evaluator and against the frozen
M1 research candidate bots/m1_potodds.py with MARGIN=0.15.  READ-ONLY with respect to every bot file.

  S. static identity: sha256, imports, forbidden names, parameters, signature, unregistered competition-style load, global random untouched
  E. evaluator: tables, 28 hand-derived cases, 10 ordering cases, every 5-card hand, 1.0M 7-card + 200k 6-card + 20k 8/9-card + 900k restricted
     hands (NEW seeds, not those of analysis/verify_evaluator.py) against poker.internals.hand.evaluate; 500k ordering/tie pairs;
     malformed input; the port's scores against the M1 candidate's on the same hands
  P. policy: identical Action AND identical equity estimate against the F reference on 1,000 push-test states + 9,000 more, 20,000 wide
     "edge" states (2-9 seats, empty and tiny stacks, all-in, bets above the blind, no live opponent, odd min_raise), and every decision in
     real tournaments (EX13 and DUP28, block portpar)
  L. action legality / contract, the engine's push-time test (check_states), the container's JSON validator, and the REAL container entry point
     (python -m poker.internals.sandbox, the same module the Docker image runs) driven over its stdin/stdout JSON protocol
  R. runtime: import time and memory in fresh interpreters, decision latency (memo cleared, so no cache help), worst-case 8-opponent spots,
     determinism under PYTHONHASHSEED 0/1/4242/31337
Run (stdout is the report; ~10 minutes):  ..\\poker-bot\\.venv\\Scripts\\python.exe -B -s -P analysis\\verify_port.py
"""
import ast, collections, hashlib, importlib.util, inspect, itertools, json, os, random, statistics, subprocess, sys, time, tracemalloc

HERE = os.path.dirname(os.path.abspath(__file__))
HARNESS = os.path.dirname(HERE)
sys.path.insert(0, HARNESS)
from hx import loader, runner  # noqa: E402
from hx.engine import load_engine  # noqa: E402

cfg = json.load(open(os.path.join(HARNESS, "config.json"), encoding="utf-8"))
E = load_engine(cfg["engine_repo"])
PORT_PATH = os.path.join(HARNESS, "submission_candidate", "myAI.py")
STUB_PATH = os.path.join(cfg["submission_repo"], "myAI.py")
failures, checks = [], 0


def check(name, ok, detail=""):
    global checks
    checks += 1
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}" + (f"  -- {detail}" if detail else ""), flush=True)
    if not ok:
        failures.append(name)


def rss_mb():
    try:
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [(n, ctypes.c_size_t) for n in (
                "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
        k32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        pmc = PMC(); pmc.cb = ctypes.sizeof(PMC)
        ok = psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb)
        return pmc.WorkingSetSize / 2**20 if ok else float("nan")
    except Exception:
        return float("nan")


def proc_mb(pid):
    """(working set, peak working set) in MiB of another process, or (nan, nan)."""
    try:
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [(n, ctypes.c_size_t) for n in (
                "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
        k32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
        k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.CloseHandle.argtypes = [wintypes.HANDLE]
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        h = k32.OpenProcess(0x1010, False, pid)  # QUERY_LIMITED_INFORMATION | VM_READ
        pmc = PMC(); pmc.cb = ctypes.sizeof(PMC)
        ok = psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb)
        k32.CloseHandle(h)
        return (pmc.WorkingSetSize / 2**20, pmc.PeakWorkingSetSize / 2**20) if ok else (float("nan"), float("nan"))
    except Exception:
        return (float("nan"), float("nan"))


def tree_mb(pid):
    """Largest (working set, peak) among a process and its children: the venv's python.exe is a launcher that starts the real interpreter."""
    pids = [pid]
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", f"(Get-CimInstance Win32_Process -Filter 'ParentProcessId={pid}').ProcessId"],
                             capture_output=True, text=True, timeout=60).stdout.split()
        pids += [int(x) for x in out if x.isdigit()]
    except Exception:
        pass
    return max((proc_mb(x) for x in pids), key=lambda t: t[0] if t[0] == t[0] else -1.0)


def load_like_sandbox(path, strict=True):
    """sandbox.py:347-350: module name "myAI", exec_module, not registered in sys.modules."""
    spec = importlib.util.spec_from_file_location("myAI", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module._STRICT = strict
    return module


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
    """Stricter, policy-level properties: a raise never asks for more than the stack after calling, only when somebody can call it."""
    if action.kind is not E.Action.Kind.RAISE:
        return None
    me = state.my_player
    cur = max(p.chips_bet for p in state.players)
    most = me.chips_in_stack - max(0, cur - me.chips_bet)
    if not 1 <= action.amount <= most:
        return f"raise {action.amount} outside 1..{most}"
    if not any(p.chips_in_stack > 0 for p in state.players if p is not me and not p.has_folded):
        return "raise although nobody left can call"
    if cur > state.big_blind:
        return "raise although somebody already bet above the big blind (the policy only min-raises unopened pots)"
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


def digest_child():
    """Subprocess entry: actions and the exact equity estimate of 600 sample states, hashed."""
    P = load_like_sandbox(PORT_PATH)
    rng = random.Random("digest/port")
    h = hashlib.sha256()
    for _ in range(600):
        s = E.score_mod.sample_state(rng)
        h.update(repr(P.myAI(s)).encode())
        v = P._view(s)
        if v.n_live:
            h.update(repr(P._equity(v.hole, v.board, v.n_live, P.TRIALS_PRE if v.street == 0 else P.TRIALS_POST)).encode())
    print(h.hexdigest())


IMPORT_CHILD = inspect.getsource(rss_mb) + '''
import importlib.util, json, sys, time, tracemalloc
t0 = time.perf_counter()
import poker.action, poker.card, poker.game_state
t1 = time.perf_counter()
rss_a = rss_mb()
tracemalloc.start()
t2 = time.perf_counter()
spec = importlib.util.spec_from_file_location("myAI", sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
t3 = time.perf_counter()
cur, peak = tracemalloc.get_traced_memory()
tracemalloc.stop()
t4 = time.perf_counter()
spec = importlib.util.spec_from_file_location("myAI", sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
t5 = time.perf_counter()
print(json.dumps({"iface_ms": (t1 - t0) * 1e3, "import_traced_ms": (t3 - t2) * 1e3, "import_ms": (t5 - t4) * 1e3, "alloc_kib": cur / 1024, "peak_kib": peak / 1024, "rss_before": rss_a, "rss_after": rss_mb()}))
'''


def container(path, states, label):
    """Run the REAL container entry point (python -m poker.internals.sandbox) and speak its JSON protocol."""
    env = dict(os.environ, PYTHONPATH=str(E.repo), PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1")
    t0 = time.perf_counter()
    p = subprocess.Popen([sys.executable, "-B", "-s", "-P", "-m", "poker.internals.sandbox", path, "1.0", f"portcheck/{label}"], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=HARNESS, text=True, bufsize=1)
    ready = json.loads(p.stdout.readline())
    ready_s = time.perf_counter() - t0
    mem_ready = tree_mb(p.pid)
    replies, lat = [], []
    for i, s in enumerate(states, 1):
        t = time.perf_counter()
        p.stdin.write(json.dumps({"id": i, "state": E.sandbox.state_to_json(s)}) + "\n")
        p.stdin.flush()
        line = p.stdout.readline()
        lat.append(time.perf_counter() - t)
        replies.append(json.loads(line))
    mem_end = tree_mb(p.pid)
    p.stdin.close()
    p.wait(timeout=20)
    return {"ready": ready, "ready_s": ready_s, "mem_ready": mem_ready, "mem_end": mem_end, "replies": replies, "lat": lat, "stderr": p.stderr.read(), "rc": p.returncode}


def main():
    print(f"== port under test: {PORT_PATH}")
    raw = open(PORT_PATH, "rb").read()
    nlines = raw.count(b"\n")
    print(f"  sha256 {hashlib.sha256(raw).hexdigest()}  ({len(raw):,} bytes, {nlines} lines)")
    port_spec = loader.resolve("file:" + PORT_PATH.replace("\\", "/"), cfg)
    ref_spec = loader.resolve("cand:m1_potodds?MARGIN=0.15", cfg)
    ctl_spec = loader.resolve("cand:m1_potodds", cfg)
    print(f"  snapshot id {port_spec.id}; frozen F reference {ref_spec.id} (cand:m1_potodds?MARGIN=0.15); M1 control {ctl_spec.id}")
    check("the snapshot the harness will play is byte-identical to the file under test", open(port_spec.path, "rb").read() == raw)

    # ------------------------------------------------------------------ S
    print("\n== S. static identity and loading")
    tree = ast.parse(raw.decode("utf-8"))
    imports = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.add(node.module)
    check("imports are exactly random, time, poker.action, poker.card, poker.game_state", imports == {"random", "time", "poker.action", "poker.card", "poker.game_state"}, str(sorted(imports)))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    banned = {"open", "exec", "eval", "compile", "__import__", "print", "input", "os", "sys", "subprocess", "socket", "runner", "loader", "internals", "evaluate", "seed", "shuffle", "getstate", "setstate"}
    check("no file, process, network, dynamic-code, print or global-random calls in the code", not (names & banned), str(sorted(names & banned)))
    imports_inside = [n for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) for n in ast.walk(f) if isinstance(n, (ast.Import, ast.ImportFrom))]
    check("no import inside any function (nothing is resolved lazily during a hand)", not imports_inside)
    P = load_like_sandbox(PORT_PATH)
    R = loader.load(E, ref_spec, strict=True).module
    C = loader.load(E, ctl_spec, strict=True).module
    check("loaded as module 'myAI' with exec_module and NOT registered in sys.modules", "myAI" not in sys.modules)
    check("callable myAI exists", callable(P.myAI))
    sig = inspect.signature(P.myAI)
    check("entry point is exactly myAI(state: GameState) -> Action", list(sig.parameters) == ["state"] and sig.parameters["state"].annotation is E.GameState and sig.return_annotation is E.Action, str(sig))
    check("MARGIN=0.15, TRIALS_PRE=300, TRIALS_POST=300, BUDGET_S=0.2", (P.MARGIN, P.TRIALS_PRE, P.TRIALS_POST, P.BUDGET_S) == (0.15, 300, 300, 0.2), str((P.MARGIN, P.TRIALS_PRE, P.TRIALS_POST, P.BUDGET_S)))
    check("the F reference really is m1_potodds with MARGIN=0.15 and everything else at the M1 defaults",
          (R.MARGIN, R.TRIALS_PRE, R.TRIALS_POST, R.MINRAISE, R.MINRAISE_EQ, R.EXACT_RIVER, R.SHORT_BB, R.RANGE_PCT, R.BUDGET_S) == (0.15, 300, 300, True, None, False, 0.0, 0.0, 0.2))
    random.seed(123)
    st = random.getstate()
    for s in push_states(200, 77):
        P.myAI(s)
    check("200 decisions leave Python's global random state untouched", random.getstate() == st)
    check("the harness's counters exist (_fallbacks, _guard_fired)", hasattr(P, "_fallbacks") and hasattr(P, "_guard_fired"))

    # ------------------------------------------------------------------ E
    print("\n== E. evaluator against poker.internals.hand.evaluate (engine) -- NEW seeds, exhaustive 5-card sweep")
    DECK = [E.Card(r, s) for r in E.Rank for s in E.Suit]
    ref = E.hand.evaluate
    check("card_index agrees with the engine deck enumeration for all 52 cards", [P.card_index(c) for c in DECK] == list(range(52)))
    check("the two lookup tables are identical to the M1 candidate's", P._STRAIGHT == C._STRAIGHT and P._TOP5 == C._TOP5 and P._FIELDS == C._FIELDS)
    Rk = {c: i for i, c in enumerate("23456789TJQKA")}
    Sk = {c: i for i, c in enumerate("shdc")}

    def hand(text):
        return [Rk[t[0]] * 4 + Sk[t[1]] for t in text.split()]

    CASES = [
        ("royal flush", "As Ks Qs Js Ts 2h 3d", (8, 14)), ("royal flush on a board with a pair of aces", "As Ks Qs Js Ts Ah Ad", (8, 14)),
        ("steel wheel", "As 2s 3s 4s 5s Kh Kd", (8, 5)), ("six-high straight flush", "As 2s 3s 4s 5s 6s Kd", (8, 6)),
        ("straight flush inside a 6+ card flush", "9h 8h 7h 6h 5h Ah 2h", (8, 9)),
        ("flush, not a straight flush, although a straight exists across suits", "9h 8h 7h 6d 5h Ah 2h", (5, 14, 9, 8, 7, 5)),
        ("quads with a trips kicker", "9s 9h 9d 9c 5s 5h 5d", (7, 9, 5)), ("quads: kicker is the best other card even from a pair", "9s 9h 9d 9c Ks 2h 2d", (7, 9, 13)),
        ("full house, two trips: higher on top", "As Ah Ad Ks Kh Kd 2c", (6, 14, 13)), ("full house, trips + two pairs: higher pair plays", "As Ah Ad Ks Kh Qd Qc", (6, 14, 13)),
        ("full house, lower pair never chosen", "7s 7h 7d 2s 2h 3d 3c", (6, 7, 3)), ("flush beats a straight from the same cards", "2s 4s 6s 8s Ts 9h 7d", (5, 10, 8, 6, 4, 2)),
        ("flush: five highest of six suited", "As Ks Qs Js 9s 8s 2h", (5, 14, 13, 12, 11, 9)), ("wheel is five high", "As 2h 3d 4c 5s 9h Kd", (4, 5)),
        ("wheel loses to six-high", "As 2h 3d 4c 5s 6h Kd", (4, 6)), ("broadway", "As Kh Qd Jc Ts 2h 3d", (4, 14)),
        ("straight with an inner pair", "9s 8h 8d 7c 6s 5h 2d", (4, 9)), ("six in a row: highest straight", "5s 6h 7d 8c 9s Th 2d", (4, 10)),
        ("trips, two best kickers", "8s 8h 8d As Kh 2d 3c", (3, 8, 14, 13)), ("two pair, kicker from a third pair", "As Ah Ks Kh Qd Qc 2d", (2, 14, 13, 12)),
        ("two pair, best remaining kicker", "As Ah Ks Kh 9d 3c 2d", (2, 14, 13, 9)), ("pair, three best kickers", "As Ah Kd Qc 9s 3h 2d", (1, 14, 13, 12, 9)),
        ("high card", "As Kh Qd Jc 9s 7h 2d", (0, 14, 13, 12, 11, 9)), ("straight on the board", "9s 8h 7d 6c 5s 2h 3d", (4, 9)),
        ("five cards: flush", "2s 5s 7s 9s Js", (5, 11, 9, 7, 5, 2)), ("five cards: wheel", "As 2h 3d 4c 5s", (4, 5)),
        ("five cards: pair", "2s 2h 7d 9c Js", (1, 2, 11, 9, 7)), ("six cards: quads and a pair", "Ts Th Td Tc 4s 4h", (7, 10, 4)),
    ]
    bad = [n for n, t, w in CASES if not (P.unpack(P.score(hand(t))) == w == ref([DECK[i] for i in hand(t)]))]
    check(f"{len(CASES)} hand-derived cases: port, engine and the expectation from the rules of poker all agree", not bad, str(bad))
    ORDER = [("steel wheel < six-high straight flush", "As 2s 3s 4s 5s Kh Kd", "As 2s 3s 4s 5s 6s Kd", -1), ("wheel < six-high straight", "As 2h 3d 4c 5s 9h Kd", "2s 3h 4d 5c 6s Kh Qd", -1),
             ("flush: 5th card decides", "As Ks Qs Js 9s 2h 3d", "Ah Kh Qh Jh 8h 2d 3c", 1), ("flush: 6th and 7th suited cards never count (tie)", "As Ks Qs Js 9s 3s 2s", "Ah Kh Qh Jh 9h 4h 5h", 0),
             ("trips kicker", "8s 8h 8d As Kh 2d 3c", "8c 8h 8d As Qh 2d 3c", 1), ("boat: trips beat the bigger pair", "9s 9h 9d 2s 2h Kd Qc", "8s 8h 8d As Ah Kd Qc", 1),
             ("two pair: second pair decides", "As Ah Ks Kh 2d 3c 4d", "Ac Ad Qs Qh 2d 3c 4d", 1), ("two pair identical (tie)", "As Ah Ks Kh 9d 3c 2d", "Ac Ad Kc Kd 9h 3s 2h", 0),
             ("quads: bigger quads", "3s 3h 3d 3c Ad Kc 2d", "2s 2h 2d 2c Ad Kc 3d", 1), ("pair: fourth card breaks the tie", "As Ah Kd Qc 9s 3h 2d", "Ac Ad Kh Qs 8s 3c 2h", 1)]
    sgn = lambda a, b: (a > b) - (a < b)  # noqa: E731
    bad = [n for n, a, b, w in ORDER if not (sgn(P.score(hand(a)), P.score(hand(b))) == w == sgn(ref([DECK[i] for i in hand(a)]), ref([DECK[i] for i in hand(b)])))]
    check(f"{len(ORDER)} named ordering / tie cases agree with the engine and the expectation", not bad, str(bad))

    seen = collections.Counter()

    def bulk(name, hands):
        t = time.perf_counter()
        n = bad_n = vs_m1 = 0
        first = None
        for cards in hands:
            mine = P.score(cards)
            theirs = ref([DECK[i] for i in cards])
            n += 1
            seen[theirs[0]] += 1
            if P.unpack(mine) != theirs:
                bad_n += 1
                first = first or (cards, P.unpack(mine), theirs)
            vs_m1 += mine != C.score(cards)
        check(f"{name}: {n:,} hands, decoded tuple identical to the engine's; {vs_m1} differ from the M1 candidate's int", bad_n == 0 and vs_m1 == 0,
              f"{time.perf_counter() - t:.0f} s" + (f"; first mismatch {first}" if first else ""))

    bulk("every 5-card hand (all C(52,5))", itertools.combinations(range(52), 5))
    rng = random.Random(71)
    bulk("random 7-card hands, seed 71", (rng.sample(range(52), 7) for _ in range(1_000_000)))
    rng = random.Random(72)
    bulk("random 6-card hands, seed 72", (rng.sample(range(52), 6) for _ in range(200_000)))
    rng = random.Random(73)
    bulk("random 8- and 9-card hands, seed 73", (rng.sample(range(52), rng.choice((8, 9))) for _ in range(20_000)))

    def restricted(rng, count):
        for _ in range(count):
            k = rng.choice((5, 6, 7, 8))
            ranks = rng.sample(range(13), rng.choice((4, 5, 6, 7, 8)))
            if rng.random() < 0.3:
                ranks = ranks + [12, 0, 1, 2, 3][: rng.randint(2, 5)]
            suits = rng.sample(range(4), rng.choice((1, 2, 2, 3, 4)))
            pool = sorted({r * 4 + s for r in ranks for s in suits})
            if len(pool) >= k:
                yield rng.sample(pool, k)

    bulk("restricted rank/suit pools (rare categories common), seed 74", restricted(random.Random(74), 900_000))
    check("every one of the 9 categories exercised at least 5,000 times", all(seen[c] >= 5000 for c in range(9)), str({c: seen[c] for c in range(9)}))
    rng = random.Random(75)
    n_pairs = bad_n = ties = 0
    for _ in range(500_000):
        a = rng.sample(range(52), 7)
        b = a[:5] + rng.sample([c for c in range(52) if c not in a[:5]], 2) if rng.random() < 0.5 else rng.sample(range(52), 7)
        x, y = P.score(a), P.score(b)
        rx, ry = ref([DECK[i] for i in a]), ref([DECK[i] for i in b])
        n_pairs += 1
        ties += rx == ry
        bad_n += sgn(x, y) != sgn(rx, ry)
    check(f"{n_pairs:,} random pairs ({ties:,} exact ties): comparison sign identical to the engine's tuple comparison (seed 75)", bad_n == 0)
    rejected = 0
    for name, cards in [("duplicate", [0, 4, 8, 12, 16, 20, 0]), ("four cards", [0, 4, 8, 12]), ("index 52", [0, 4, 8, 12, 16, 20, 52]), ("negative", [0, 4, 8, 12, 16, 20, -1]),
                        ("float", [0, 4, 8, 12, 16, 20, 1.0]), ("bool", [0, 4, 8, 12, 16, 20, True]), ("string", [0, 4, 8, 12, 16, 20, "7"]), ("None", [0, 4, 8, 12, 16, 20, None])]:
        try:
            P.score_checked(cards)
        except (ValueError, TypeError):
            rejected += 1
    check("score_checked rejects all 8 malformed hands (duplicate, 4 cards, 52, -1, 1.0, True, '7', None)", rejected == 8, f"{rejected}/8")

    # ------------------------------------------------------------------ P
    print("\n== P. policy parity against the F reference (m1_potodds?MARGIN=0.15), both strict")
    first_diffs = []

    def compare_states(label, states):
        n = diff = eqdiff = nbad = nctr = shoves = 0
        kinds = collections.Counter()
        for s in states:
            a_ref, a_port = R.myAI(s), P.myAI(s)
            n += 1
            kinds[a_port.kind.value] += 1
            if a_ref != a_port:
                diff += 1
                if len(first_diffs) < 5:
                    first_diffs.append((label, repr(a_ref), repr(a_port), repr(s)[:300]))
            v = R._view(s)
            if v.n_live:
                trials = R.TRIALS_PRE if v.street == 0 else R.TRIALS_POST
                eqdiff += R._equity(v.hole, v.board, v.n_live, trials, v.n_ranged) != P._equity(v.hole, v.board, v.n_live, trials)
            nbad += legal(s, a_port) is not None
            nctr += contract(s, a_port) is not None
            shoves += a_port.kind is E.Action.Kind.RAISE and a_port.amount == v.most
        check(f"{label}: {n:,} states, identical Action to the F reference ({diff} differ), identical equity ({eqdiff} differ), legal ({nbad} not), contract ({nctr} violations)",
              diff == 0 and eqdiff == 0 and nbad == 0 and nctr == 0, f"actions {dict(kinds)}; all-in raises {shoves}" + (f"; first {first_diffs[:2]}" if first_diffs else ""))

    compare_states("engine push-test states, seed 0 (the 1,000 that check_states uses)", push_states(1000, 0))
    compare_states("more push-test states, seed 1", push_states(9000, 1))
    rng = random.Random(2)
    compare_states("wide 'edge' states (2-9 seats, empty/tiny stacks, all-in, bets above BB, no live opponent), seed 2", (edge_state(rng) for _ in range(20000)))
    print(f"  counters after all that: port fallbacks {P._fallbacks}, guard firings {P._guard_fired}; reference fallbacks {R._fallbacks}, guard firings {R._guard_fired}")
    check("zero exceptions (fallbacks) and zero guard firings in the port and in the reference", P._fallbacks == P._guard_fired == R._fallbacks == R._guard_fired == 0)

    # real tournaments: every decision of the subject, shadowed
    print("\n== P2. every decision in real tournaments (block portpar): action AND equity, port vs F reference")
    tally = collections.Counter()
    lat_p, lat_r = [], []
    kinds = collections.Counter()
    for field, count in (("EX13", 40), ("DUP28", 8)):
        fd = runner.field_def(cfg, field)
        bots = runner.field_bots(cfg, fd)
        for k in range(count):
            ros = runner.derive_roster(fd, "portpar", k)
            names = runner.entrant_names(ros["order_specs"], {**bots, runner.SUBJECT: port_spec})
            ref_ld, port_ld = loader.load(E, ref_spec, strict=True), loader.load(E, port_spec, strict=True)

            def shadow(state, rl=ref_ld, pl=port_ld):
                t0 = time.perf_counter(); a_r = rl.fn(state); t1 = time.perf_counter(); a_p = pl.fn(state); t2 = time.perf_counter()
                lat_r.append(t1 - t0); lat_p.append(t2 - t1)
                tally["seen"] += 1
                kinds[a_p.kind.value] += 1
                tally["diff_act"] += a_r != a_p
                tally["bad"] += legal(state, a_p) is not None
                tally["contract"] += contract(state, a_p) is not None
                v = rl.module._view(state)
                if v.n_live:
                    trials = rl.module.TRIALS_PRE if v.street == 0 else rl.module.TRIALS_POST
                    tally["diff_eq"] += rl.module._equity(v.hole, v.board, v.n_live, trials, v.n_ranged) != pl.module._equity(v.hole, v.board, v.n_live, trials)
                return a_p

            ais = []
            for spec, name in zip(ros["order_specs"], names):
                if spec == runner.SUBJECT:
                    ais.append((name, shadow))
                else:
                    ld = loader.load(E, bots[spec], strict=True)
                    ais.append((name, runner.wrap(E, ld, cfg, runner.Diag())))
            random.seed(f"{field}/portpar/{k}")
            tour = E.Tournament(ais=ais, rules=E.Rules(), seed=ros["seed"])
            tour.play()
            assert tour.is_over()
            tally["fallback+guard"] += port_ld.module._fallbacks + port_ld.module._guard_fired + ref_ld.module._fallbacks + ref_ld.module._guard_fired
    check(f"{tally['seen']:,} decisions in 40 EX13 + 8 DUP28 tournaments: identical action every time ({tally['diff_act']} differ), identical equity ({tally['diff_eq']} differ)",
          tally["diff_act"] == 0 and tally["diff_eq"] == 0, str(dict(kinds)))
    check("every in-play action legal and within the contract; no fallback and no guard firing", tally["bad"] == tally["contract"] == tally["fallback+guard"] == 0, str(dict(tally)))
    print(f"  in-play decision latency (ms, memo warm as in a game) port: p50 {q(lat_p, .5) * 1e3:.2f} p99 {q(lat_p, .99) * 1e3:.1f} max {max(lat_p) * 1e3:.1f} | F reference: p50 {q(lat_r, .5) * 1e3:.2f} p99 {q(lat_r, .99) * 1e3:.1f} max {max(lat_r) * 1e3:.1f}")

    # ------------------------------------------------------------------ L
    print("\n== L. interface: push-time test, JSON validator, edge handling, the real container entry point")
    P2 = load_like_sandbox(PORT_PATH)
    fails = E.score_mod.check_states(P2.myAI)
    check(f"the engine's push-time test check_states (1,000 states, 1 s each), _STRICT on: {len(fails)} failures, fallbacks {P2._fallbacks}, guard {P2._guard_fired}", not fails and P2._fallbacks == P2._guard_fired == 0, str(fails[:1]))
    P3 = load_like_sandbox(PORT_PATH, strict=False)
    fails3 = E.score_mod.check_states(P3.myAI)
    check(f"the same with _STRICT off (the production configuration): {len(fails3)} failures, fallbacks {P3._fallbacks}", not fails3 and P3._fallbacks == 0)
    bad_json = n_json = 0
    rng = random.Random(3)
    for s in itertools.chain(push_states(2000, 4), (edge_state(rng) for _ in range(2000))):
        a = P.myAI(s)
        j = json.loads(json.dumps(E.sandbox.action_to_json(a)))
        try:
            back = E.sandbox.action_from_json(j)
            ok = back == a and (j["amount"] is None or type(j["amount"]) is int)
        except Exception:
            ok = False
        n_json += 1
        bad_json += not ok
    check(f"{n_json:,} actions survive the container's JSON validator (action_to_json -> json -> action_from_json) unchanged; no bool or float amounts", bad_json == 0, f"{bad_json} rejected")

    # degenerate / invalid states: the production module must answer with a legal default, never raise
    P4 = load_like_sandbox(PORT_PATH, strict=False)

    def mk(hole, others, pot=0, board=(), bb=2, stack=100, min_raise=None):
        m = E.MyPlayer(blind=None, chips_in_stack=stack, chips_bet=0, hole_cards=set(hole))
        return E.GameState(my_player=m, players=[m] + others, chips_in_pot=pot, community_cards=set(board), big_blind=bb, small_blind=bb // 2, min_raise=min_raise)

    degenerate = [
        ("a single hole card (invalid)", mk([DECK[0]], [E.Player(chips_in_stack=100, chips_bet=10)], pot=10)),
        ("hole card also on the board (invalid)", mk([DECK[0], DECK[5]], [E.Player(chips_in_stack=100, chips_bet=10)], pot=10, board=[DECK[0], DECK[9], DECK[17]])),
        ("no other player listed", mk([DECK[0], DECK[5]], [])),
        ("big_blind 0 and min_raise 0", mk([DECK[0], DECK[5]], [E.Player(chips_in_stack=50, chips_bet=0)], bb=0, min_raise=0)),
        ("everybody else all-in for more than I have", mk([DECK[0], DECK[5]], [E.Player(chips_in_stack=0, chips_bet=500)], pot=500, stack=30)),
        ("five unrelated cards on the board plus a dealt-out player", mk([DECK[0], DECK[5]], [E.Player(chips_in_stack=100, chips_bet=0, has_folded=True)], board=DECK[10:15])),
    ]
    for name, s in degenerate:
        before = P4._fallbacks
        try:
            a = P4.myAI(s)
            ok = isinstance(a, E.Action) and legal(s, a) is None
            detail = f"{a!r}, fallback {'yes' if P4._fallbacks > before else 'no'}"
        except Exception as e:
            ok, detail = False, f"raised {type(e).__name__}: {e}"
        check(f"degenerate state, production mode: {name} -> a legal Action, no exception", ok, detail)

    print("  -- the real container entry point: python -m poker.internals.sandbox <myAI.py> 1.0 <seed>, JSON over stdin/stdout, PYTHONHASHSEED=0 --")
    states = push_states(1000, 0)
    stub = container(STUB_PATH, states[:50], "stub")
    run = container(PORT_PATH, states, "port")
    check("the official stub loads in the container entry point (control for the harness itself)", stub["ready"].get("ready") is True and stub["rc"] == 0, str(stub["ready"]))
    check("the port loads in the container entry point: {'id': 0, 'ready': True}", run["ready"] == {"id": 0, "ready": True} and run["rc"] == 0, f"{run['ready']} rc={run['rc']}")
    probs = [r for r in run["replies"] if "problem" in r]
    check(f"1,000 requests answered in the container process: {len(probs)} problems reported", len(probs) == 0 and len(run["replies"]) == 1000, str(probs[:2]))
    mism = invalid = 0
    for s, r in zip(states, run["replies"]):
        try:
            a = E.sandbox.action_from_json(r["action"])
        except Exception:
            invalid += 1
            continue
        mism += a != P.myAI(s)
    check(f"every container reply passes the host's action_from_json ({invalid} rejected) and equals the in-process decision ({mism} differ)", invalid == 0 and mism == 0)
    check("nothing written to the container's stderr log (no print, no traceback)", run["stderr"].strip() == "", run["stderr"][:200])
    print(f"  container start-up to 'ready': port {run['ready_s']:.2f} s, official stub {stub['ready_s']:.2f} s; process working set after load {run['mem_ready'][0]:.1f} MiB (stub {stub['mem_ready'][0]:.1f}), "
          f"after 1,000 decisions {run['mem_end'][0]:.1f} MiB, peak {run['mem_end'][1]:.1f} MiB")
    cl = run["lat"]
    print(f"  round trip per request incl. JSON and pipes (ms): p50 {q(cl, .5) * 1e3:.2f} p99 {q(cl, .99) * 1e3:.1f} max {max(cl) * 1e3:.1f}")

    # ------------------------------------------------------------------ R
    print("\n== R. runtime and determinism")
    imp = []
    env = dict(os.environ, PYTHONPATH=str(E.repo), PYTHONHASHSEED="0", PYTHONDONTWRITEBYTECODE="1")
    for _ in range(7):
        r = subprocess.run([sys.executable, "-B", "-s", "-P", "-c", IMPORT_CHILD, PORT_PATH], capture_output=True, text=True, env=env, cwd=HARNESS)
        imp.append(json.loads(r.stdout))
    ms = sorted(x["import_ms"] for x in imp)
    print(f"  import of myAI.py, 7 fresh interpreters: median {statistics.median(ms):.1f} ms (min {ms[0]:.1f}, max {ms[-1]:.1f}); poker interface imports {statistics.median(x['iface_ms'] for x in imp):.1f} ms; "
          f"tracemalloc: {statistics.median(x['alloc_kib'] for x in imp):.0f} KiB kept, {statistics.median(x['peak_kib'] for x in imp):.0f} KiB peak; "
          f"process working set {statistics.median(x['rss_before'] for x in imp):.1f} -> {statistics.median(x['rss_after'] for x in imp):.1f} MiB")
    check("import takes under 250 ms in a fresh interpreter (the container allows 120 s for every bot to start, shared)", ms[-1] < 250, f"max {ms[-1]:.1f} ms")
    check("importing adds under 5 MiB of working set", statistics.median(x["rss_after"] - x["rss_before"] for x in imp) < 5)

    P5 = load_like_sandbox(PORT_PATH, strict=True)
    lat = []
    for s in push_states(3000, 5):
        P5._EQ.clear()  # no memo help: every decision pays for its rollouts
        t = time.perf_counter(); P5.myAI(s); lat.append(time.perf_counter() - t)
    print(f"  decision latency, 3,000 push-test states with the memo cleared (ms): p50 {q(lat, .5) * 1e3:.2f} p99 {q(lat, .99) * 1e3:.1f} p99.9 {q(lat, .999) * 1e3:.1f} max {max(lat) * 1e3:.1f}")
    check("p99 < 100 ms and max < 250 ms on those states (preliminary local gate; NOT the sandbox's 1 s)", q(lat, .99) * 1e3 < 100 and max(lat) * 1e3 < 250)
    rng = random.Random(6)  # worst case: 8 live opponents, facing a bet, every street
    worst = []
    for _ in range(600):
        deck = [E.Card(r, s) for r in E.Rank for s in E.Suit]
        rng.shuffle(deck)
        street = rng.choice([0, 3, 4, 5])
        me = E.MyPlayer(blind=None, chips_in_stack=rng.randint(50, 400), chips_bet=0, hole_cards={deck.pop(), deck.pop()})
        opps = [E.Player(chips_in_stack=rng.randint(50, 400), chips_bet=rng.choice([10, 20, 40])) for _ in range(8)]
        s = E.GameState(my_player=me, players=[me] + opps, chips_in_pot=sum(o.chips_bet for o in opps) + 30, community_cards={deck.pop() for _ in range(street)}, big_blind=10, small_blind=5)
        P5._EQ.clear()
        t = time.perf_counter(); P5.myAI(s); worst.append(time.perf_counter() - t)
    print(f"  worst-case spots (8 live opponents, facing a bet, memo cleared), 600 decisions (ms): p50 {q(worst, .5) * 1e3:.2f} p99 {q(worst, .99) * 1e3:.1f} max {max(worst) * 1e3:.1f}")
    check("p99 < 100 ms and max < 250 ms in the worst-case 9-seat spots", q(worst, .99) * 1e3 < 100 and max(worst) * 1e3 < 250)
    check("the compute guard never fired and no exception occurred in any latency run", P5._guard_fired == 0 and P5._fallbacks == 0)
    P5._EQ.clear()
    tracemalloc.start()
    for s in push_states(2000, 9):
        P5.myAI(s)
    cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    print(f"  memory during 2,000 decisions (tracemalloc, memo growing from empty): {cur / 1024:.0f} KiB kept, {peak / 1024:.0f} KiB peak; memo entries {len(P5._EQ)} of the {P5._EQ_LIMIT:,} limit")

    P6 = load_like_sandbox(PORT_PATH, strict=True)
    A = [repr(P6.myAI(s)) for s in push_states(300, 10)]
    P6._EQ.clear()
    B = [repr(P6.myAI(s)) for s in push_states(300, 10)]
    check("same decisions with a cold memo as with a warm one (a decision is a pure function of the state)", A == B)
    digests = {}
    for hs in ("0", "1", "4242", "31337"):
        r = subprocess.run([sys.executable, "-B", "-s", "-P", os.path.abspath(__file__), "--child-digest"], env=dict(os.environ, PYTHONHASHSEED=hs, PYTHONDONTWRITEBYTECODE="1"),
                           capture_output=True, text=True, cwd=HARNESS)
        digests[hs] = r.stdout.strip()
        if r.returncode:
            print(r.stderr[-400:])
    check("600 decisions + their exact equity estimates hash identically under PYTHONHASHSEED 0 / 1 / 4242 / 31337", len(set(digests.values())) == 1 and all(len(d) == 64 for d in digests.values()), str(digests))

    print(f"\n{checks} checks, {len(failures)} failed")
    for f in failures:
        print("FAILED:", f)
    return 1 if failures else 0


if __name__ == "__main__":
    if "--child-digest" in sys.argv:
        digest_child()
        sys.exit(0)
    sys.exit(main())
