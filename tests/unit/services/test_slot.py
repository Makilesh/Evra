"""The slot a question or a brief holds (BUILD.md §8.3), and a note job's wait for it."""

import threading
import time

from evra.services.slot import JobSlot


def test_one_job_at_a_time_until_the_app_closes() -> None:
    slot = JobSlot()
    assert slot.take()
    assert not slot.take() and slot.busy()
    slot.release()
    assert not slot.busy() and slot.take()
    slot.release()
    slot.close()
    assert not slot.take() and slot.busy()


def test_a_free_slot_is_waited_for_not_at_all() -> None:
    slot = JobSlot()
    started = time.monotonic()
    assert slot.wait_free(5.0)
    assert time.monotonic() - started < 1.0
    assert slot.take()  # waiting takes nothing


def test_a_wait_ends_when_the_job_gives_the_slot_back() -> None:
    slot = JobSlot()
    assert slot.take()
    threading.Timer(0.1, slot.release).start()
    started = time.monotonic()
    assert slot.wait_free(5.0)
    assert 0.05 <= time.monotonic() - started < 2.0
    assert not slot.busy()


def test_closing_the_app_ends_a_wait() -> None:
    slot = JobSlot()
    assert slot.take()
    threading.Timer(0.1, slot.close).start()
    started = time.monotonic()
    assert slot.wait_free(5.0)
    assert time.monotonic() - started < 2.0


def test_a_slot_held_past_the_wait_is_waited_for_no_longer() -> None:
    slot = JobSlot()
    assert slot.take()
    assert not slot.wait_free(0.05)
    assert slot.busy()  # the job still holds it
