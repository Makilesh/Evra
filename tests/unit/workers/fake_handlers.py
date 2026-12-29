"""Handler factories that run inside spawned test workers."""

import os
import signal
import struct
import time
import zlib
from typing import Any


def echo(**config: Any) -> Any:
    def handle(op: str, payload: Any) -> Any:
        if op == "echo":
            return payload
        if op == "config":
            return config
        if op == "boom":
            raise ValueError("secret content that must not cross the pipe")
        if op == "die":
            os._exit(3)
        if op == "pid":
            return os.getpid()
        if op == "sleep":  # simulates a hung model (payload may be large)
            time.sleep(payload["s"])
            return "slept"
        if op == "sigint":  # is Ctrl+C ignored inside the worker?
            return signal.getsignal(signal.SIGINT) == signal.SIG_IGN
        raise KeyError(op)

    return handle


def fake_asr(**config: Any) -> Any:
    def handle(op: str, payload: Any) -> Any:
        if op == "ping":
            return "pong"
        samples = len(payload["pcm"]) // 2
        end = samples * 1000 // 16_000
        return [
            {
                "start_ms": 0,
                "end_ms": end,
                "text": "hello there",
                "words": [
                    {"start_ms": 0, "end_ms": end // 2, "text": "hello"},
                    {"start_ms": end // 2, "end_ms": end, "text": "there"},
                ],
            }
        ]

    return handle


def checksum(text: str) -> int:
    return zlib.crc32(text.encode()) & 0x7FFF


def fake_tts(**config: Any) -> Any:
    """Answers with three samples: a checksum of the text, one of the voice's id, -1."""

    def handle(op: str, payload: Any) -> Any:
        if op == "ping":
            return "pong"
        samples = (checksum(payload["text"]), checksum(payload["voice_id"]), -1)
        return {"pcm": struct.pack("<3h", *samples), "sample_rate": 24_000, "retries": 2}

    return handle
