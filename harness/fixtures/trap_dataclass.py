"""TEST FIXTURE ONLY: reproduces the load trap found in the audit.

The tournament container (poker/internals/sandbox.py:347-349) and load_ais (poker.py:40-46) execute the bot's file in a module
that is NOT registered in sys.modules. On CPython 3.13 a @dataclass in a module that also uses
`from __future__ import annotations` then fails at import with
    AttributeError: 'NoneType' object has no attribute '__dict__'
A bot like this still passes the GitHub push test (that imports normally) and then checks or folds every hand in the tournament.
"""
from __future__ import annotations

from dataclasses import dataclass

from poker.action import Action


@dataclass
class Memory:
    hands: int = 0


MEMORY = Memory()


def myAI(state):
    me = state.my_player
    return Action.check() if me.chips_bet >= max(p.chips_bet for p in state.players) else Action.fold()
