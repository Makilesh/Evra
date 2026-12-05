"""Loudness for a level meter: the recording's two meters and the welcome window's mic check
read on one scale, so a voice fills them the same."""

from __future__ import annotations

import math

SILENCE_DB = -60.0  # the meter's empty end; 0 dBFS fills it


def meter_level(rms: float) -> float:
    """An RMS of full scale (0..1) on the meter's 0..1: -60 dBFS -> 0, 0 dBFS -> 1."""
    if rms <= 1e-6:
        return 0.0
    db = 20 * math.log10(rms)
    return min(1.0, max(0.0, (db - SILENCE_DB) / -SILENCE_DB))
