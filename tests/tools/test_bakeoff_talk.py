import numpy as np

from tools.bakeoff_talk import RATE, joined, loud_end


def test_a_pause_runs_from_the_last_loud_sound_to_the_next() -> None:
    quiet, loud = np.zeros(500, dtype=np.float32), np.full(1000, 0.5, dtype=np.float32)
    clip = np.concatenate([quiet, loud, quiet])
    assert loud_end(clip) == 1500
    assert loud_end(quiet) == 0
    whole = joined(clip, 0.5, clip)
    assert np.flatnonzero(whole[1500:])[0] == RATE // 2
    assert loud_end(whole) == 1500 + RATE // 2 + 1000
