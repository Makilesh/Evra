"""Microphone capture with sounddevice (BUILD.md §5.1)."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from evra.audio.devices_lock import SOUND_DEVICES, DeviceWait
from evra.audio.ringbuffer import ChunkRing
from evra.capture.devices import MME_NAME_LIMIT, full_name
from evra.capture.sources import MIC_PRIVACY_HINT, MicUnavailableError


def _sounddevice() -> Any:
    import sounddevice

    return sounddevice


def list_input_devices(backend: Any = None) -> list[dict[str, object]]:
    sd = backend or _sounddevice()
    with SOUND_DEVICES:
        devices = sd.query_devices()
    return [
        {"index": i, "name": d["name"], "rate": d["default_samplerate"]}
        for i, d in enumerate(devices)
        if d["max_input_channels"] > 0
    ]


class MicSource:
    """`wait`: how long its first opening may wait for other sound devices; else without limit."""

    pads_silence = False

    def __init__(
        self,
        device: int | str | None = None,
        *,
        backend: Any = None,
        now_ns: Callable[[], int] = time.monotonic_ns,
        wait: DeviceWait | None = None,
    ) -> None:
        self._sd = backend or _sounddevice()
        self._wait = wait
        try:
            with SOUND_DEVICES:
                info = self._sd.query_devices(device, kind="input")
                self.name = str(info["name"])
                if len(self.name) == MME_NAME_LIMIT:  # perhaps cut short: as list_mics shows it
                    rows = self._sd.query_devices()
                    names = [str(d["name"]) for d in rows if d["max_input_channels"] > 0]
                    self.name = full_name(self.name, names)
        except (ValueError, self._sd.PortAudioError) as exc:
            raise MicUnavailableError(f"microphone {device!r} not found", MIC_PRIVACY_HINT) from exc
        self._device = device
        self._now = now_ns
        self.native_rate = int(info["default_samplerate"])
        self.native_channels = 1
        self.latency_ns = 0
        self.ring = ChunkRing.for_duration(2.0, 0.01)
        self.overflows = 0
        self._stream: Any = None

    def _callback(self, indata: Any, frames: int, time_info: Any, status: Any) -> None:
        if status.input_overflow:
            self.overflows += 1
        self.ring.put(indata.copy(), self._now())

    def start(self) -> None:
        try:
            with self._wait.hold() if self._wait else SOUND_DEVICES:
                stream = self._sd.InputStream(
                    device=self._device,
                    samplerate=self.native_rate,
                    channels=1,
                    dtype="float32",
                    blocksize=self.native_rate // 100,
                    callback=self._callback,
                )
                try:
                    stream.start()
                except BaseException:
                    stream.close()
                    raise
        except self._sd.PortAudioError as exc:
            raise MicUnavailableError(
                f"could not open microphone {self.name!r}", MIC_PRIVACY_HINT
            ) from exc
        self._stream = stream
        self._wait = None  # reopened later, it has all the time it needs
        self.latency_ns = int(float(stream.latency) * 1e9)

    def stop(self) -> None:
        if self._stream is not None:
            with SOUND_DEVICES:
                self._stream.stop()
                self._stream.close()
            self._stream = None

    def is_active(self) -> bool:
        return self._stream is not None and bool(self._stream.active)

    def reopen(self) -> None:
        self.stop()
        self.start()
