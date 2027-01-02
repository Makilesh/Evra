"""Speaker labels before diarization. In 1:1 mode (D18) the mic is the owner and the system
audio is the other person. In a talk's copy (`notes.chat_copy`) Evra is the other speaker."""

from __future__ import annotations

from evra.constants import APP_NAME

LABELS = {0: "You", 1: "Them"}
PARTICIPANTS_1ON1 = "You (the owner of this note), Them (the other person on the call)"


PARTICIPANTS_TALK = f"You (the owner of this note), {APP_NAME} (an AI, not a person)"


def speaker_label(channel: int, origin: str = "human") -> str:
    if origin == "evra":
        return APP_NAME
    return LABELS.get(channel, f"Channel {channel}")
