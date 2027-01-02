"""One lock for everything Evra asks of PortAudio through sounddevice.

PortAudio takes no lock of its own: two threads that open, close or list devices at the same
moment can crash the process. So SOUND_DEVICES is held while a stream is opened, started, stopped
or closed, while the devices are listed again, and for the moment it takes to read that list
(which listing again frees). Never while waiting for sound to end.

Listing again frees every open stream, whoever holds this lock. So whoever does it makes things
quiet first, and lets no stream open until it is done.

It is always the last lock taken: nothing that runs under it takes another, and PortAudio's own
threads (the streams' callbacks) take none. An arrow is "may be held while taking":

    the voice's hush (VoiceService.hushed, not a lock but a wait)
      -> MeetingService._mic_opening                             -> SOUND_DEVICES
      -> MeetingService._mic_opening -> MicCheck._busy           -> SOUND_DEVICES
      -> MeetingService._mic_opening -> the Talk listener's _stream -> SOUND_DEVICES
    Player._speaker                                              -> SOUND_DEVICES
    CapturePipeline._lock (a recording's microphone reopened)    -> SOUND_DEVICES
    the Talk listener's _stream                                  -> SOUND_DEVICES

MeetingService._lock (also taken inside _mic_opening), VoiceService._lock and Player._lock are
held for moments and never while taking it.

Windows can take seconds to open a device, and one that isn't responding can keep it busy without
end. So a recording that starts waits for this lock at most RECORD_WAIT_S and then says so
(DeviceWait), and the list of microphones is told as it last was. Whoever closes a stream waits
without a limit, a running recording that is stopped too: giving up would leave the stream open.

A recording's other half, the PC's own sound (evra.capture.windows), goes through PyAudioWPatch.
That carries a PortAudio of its own, with its own device list and streams, so it needs no part
in this.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from evra.capture.sources import devices_busy

SOUND_DEVICES = threading.RLock()
RECORD_WAIT_S = 5.0  # the longest a recording waits, as it starts, for other sound devices


@contextmanager
def held_within(lock: Any, seconds: float) -> Iterator[bool]:
    """`lock` (a Lock or RLock), held if it came free in time: says whether it did."""
    held = lock.acquire(timeout=max(0.0, seconds))
    try:
        yield held
    finally:
        if held:
            lock.release()


class DeviceWait:
    """SOUND_DEVICES for one recording's start, waiting RECORD_WAIT_S at most, all its holds
    together. A MicUnavailableError when it does not come free in that time."""

    def __init__(self) -> None:
        self._left = RECORD_WAIT_S

    @contextmanager
    def hold(self) -> Iterator[None]:
        began = time.monotonic()
        with held_within(SOUND_DEVICES, self._left) as held:
            self._left -= time.monotonic() - began
            if not held:
                raise devices_busy()
            yield
