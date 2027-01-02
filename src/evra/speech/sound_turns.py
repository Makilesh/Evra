"""Plays sounds that each belong to a turn, and ends those of earlier turns.

The player forgets a stop that comes before `play` has begun, so whoever wants quiet asks until
the thread of every earlier turn has left the player. The caller's own condition is used, so that
"is this turn still wanted?" and "it is in the player now" are one step. The player stays the
caller's, and is given with each call.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Final

from evra.speech.player import Player
from evra.speech.pocket import Speech

STOP_AGAIN_S: Final = 0.01


class SoundTurns:
    def __init__(self, lock: threading.Condition) -> None:
        self._lock = lock  # guards _sounding, and all that a `wanted` reads
        self._sounding: set[int] = set()  # the turns whose threads are in the player

    def play(self, player: Player, speech: Speech, turn: int, wanted: Callable[[], bool]) -> None:
        """Blocks until the sound ends, as `Player.play` does; nothing when it is not `wanted`,
        which is asked with the lock held."""
        with self._lock:
            if not wanted():
                return
            self._sounding.add(turn)
        try:
            player.play(speech)
        finally:
            with self._lock:
                self._sounding.discard(turn)
                self._lock.notify_all()

    def end_before(self, player: Player, turn: int, within_s: float) -> bool:
        """End every sound older than `turn`, leaving a newer one alone. False when one still
        sounds after `within_s`. No older turn may be wanted any more."""
        until = time.monotonic() + within_s
        with self._lock:
            while any(older < turn for older in self._sounding):
                if time.monotonic() >= until:
                    return False
                player.stop()
                self._lock.wait(STOP_AGAIN_S)
        return True
