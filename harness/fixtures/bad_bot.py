"""TEST FIXTURE ONLY: a deliberately misbehaving bot. The harness selftest uses it to prove that every failure mode is
classified the way the engine and the weekly container treat it. MODE is overridden with e.g. fixture:bad_bot?MODE='raise'.

    raise         raises RuntimeError                     -> engine bad action (exception)
    none          returns None                            -> bad action (non-Action)
    string        returns "call"                          -> bad action (non-Action)
    check_always  checks even when facing a bet           -> bad action (check facing a bet), forced fold
    fold_always   folds even when it could check          -> NOT a bad action: a silent EV leak
    bool_raise    raise_by(True)                          -> accepted in-process, rejected by the container's JSON validator
    sys_exit      raises SystemExit                       -> the container turns it into a bad action; in-process it would crash the engine
    base_exc      raises GeneratorExit (a BaseException)  -> the container process ends: this and every later call is a bad action
    slow          sleeps longer than the (virtual) limit  -> timeout
"""
import time

from poker.action import Action

MODE = "raise"
SLEEP = 0.03


def myAI(state):
    me = state.my_player
    to_call = max(p.chips_bet for p in state.players) - me.chips_bet
    if MODE == "raise":
        raise RuntimeError("fixture: deliberate exception")
    if MODE == "none":
        return None
    if MODE == "string":
        return "call"
    if MODE == "check_always":
        return Action.check()
    if MODE == "fold_always":
        return Action.fold()
    if MODE == "bool_raise":
        return Action.raise_by(True)
    if MODE == "sys_exit":
        raise SystemExit(3)
    if MODE == "base_exc":
        raise GeneratorExit("fixture: a BaseException that the container does not catch")
    if MODE == "slow":
        time.sleep(SLEEP)
    return Action.check() if to_call <= 0 else Action.fold()
