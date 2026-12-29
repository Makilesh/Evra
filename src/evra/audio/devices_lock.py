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
      -> MeetingService._mic_opening -> MeetingService._lock     -> SOUND_DEVICES
      -> MeetingService._mic_opening -> MicCheck._busy           -> SOUND_DEVICES
    Player._speaker                                              -> SOUND_DEVICES
    CapturePipeline._lock (a recording's microphone reopened)    -> SOUND_DEVICES
    the Talk listener's _stream                                  -> SOUND_DEVICES

VoiceService._lock and Player._lock are held for moments and never while taking it.

A recording's other half, the PC's own sound (evra.capture.windows), goes through PyAudioWPatch.
That carries a PortAudio of its own, with its own device list and streams, so it needs no part
in this.
"""

from __future__ import annotations

import threading

SOUND_DEVICES = threading.RLock()
