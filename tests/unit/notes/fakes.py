import json
import math
import re
import sqlite3
import zlib
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from evra.llm.cancel import Cancel
from evra.llm.provider import ChatChunk, ChatMessage, ChatResult, Sampling
from evra.llm.stream import stop_if_set
from evra.notes.validate import CheckedBullet, CheckedNote, CheckedSection
from evra.store.meetings import MeetingStore, Utterance
from evra.store.notes import NoteStore

SAVED_NOTE = CheckedNote(
    summary=(CheckedBullet("The launch moves to October 14.", ("u1",)),),
    sections=(
        CheckedSection(
            "action_items",
            "Action items",
            (CheckedBullet("You: send the designer proposal by Thursday.", ("u2",)),),
        ),
    ),
    kept=2,
    dropped=0,
    drop_reasons={},
)


def title_reply(title: str) -> str:
    return json.dumps({"title": title})


def saved_meeting(
    conn: sqlite3.Connection, title: str, *, with_note: bool = True, with_transcript: bool = True
) -> str:
    """A finished meeting with a transcript and, unless asked not to, a saved note."""
    store = MeetingStore(conn)
    mid = store.create_meeting(
        title=title, mode="one_on_one", situation="call_headphones", template="one_on_one"
    )
    vid = store.create_transcript_version(mid, kind="live", model="fake")
    spoken = [
        (1, 0, "The launch moves to October 14."),
        (0, 9_000, "I will send the designer proposal."),
    ]
    for channel, start_ms, text in spoken if with_transcript else []:
        store.add_utterance(
            version_id=vid,
            meeting_id=mid,
            channel=channel,
            start_ms=start_ms,
            end_ms=start_ms + 5_000,
            text=text,
        )
    if with_note:
        NoteStore(conn).save_generation(
            meeting_id=mid,
            transcript_version_id=vid,
            note=SAVED_NOTE,
            provider="fake",
            model="fake:1b",
            prompt_version="a0-v1+a1-v3",
            template="one_on_one",
            tokens_in=1,
            tokens_out=1,
        )
    return mid


def _hash_vector(text: str, dims: int = 64) -> list[float]:
    """A bag of words hashed into `dims` slots, unit length: shared words raise the cosine."""
    vector = [0.0] * dims
    for word in re.findall(r"[a-z0-9']+", text.lower()):
        vector[zlib.crc32(word.encode()) % dims] += 1.0
    norm = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / norm for x in vector]


STREAM_CHARS = 5  # a string in `FakeProvider.streams` is sent this many characters a chunk


class FakeProvider:
    name = "fake"

    def __init__(
        self,
        replies: list[str],
        tokens_in: int = 100,
        truncated: bool = False,
        *,
        streams: list[str | list[ChatChunk]] | None = None,
        gpu: float | None = 1.0,
    ) -> None:
        self.replies = list(replies)
        self.truncated = truncated
        self.tokens_in = tokens_in
        self.calls: list[list[ChatMessage]] = []
        self.models = ["fake:1b"]
        self.loaded: list[str] = []
        self.embed_calls: list[list[str]] = []
        self.reply_room: list[int | None] = []  # each chat call's own reply room, if any
        # each chat_stream call's reply: a string is cut into chunks, then a done chunk
        self.streams: list[str | list[ChatChunk]] = list(streams or [])
        # each chat_stream call: (messages, sampling, think, max_output_tokens)
        self.stream_calls: list[tuple[list[ChatMessage], Sampling, bool, int]] = []
        self.gpu = gpu  # gpu_share's answer: None is "not loaded", below 1.0 partly on the CPU

    def load(self, model: str) -> None:
        self.loaded.append(model)

    def chat_json(
        self,
        model: str,
        messages: Sequence[ChatMessage],
        schema: Mapping[str, Any],
        *,
        max_output_tokens: int | None = None,
        cancel: Cancel | None = None,
    ) -> ChatResult:
        stop_if_set(cancel)  # stopped before it starts: nothing is sent or recorded
        self.calls.append(list(messages))
        self.reply_room.append(max_output_tokens)
        return ChatResult(self.replies.pop(0), self.tokens_in, 50, 0.5, self.truncated)

    def chat_stream(
        self,
        model: str,
        messages: Sequence[ChatMessage],
        *,
        sampling: Sampling,
        think: bool,
        max_output_tokens: int,
        cancel: Cancel | None = None,
    ) -> Iterator[ChatChunk]:
        """The next of `streams`: a string as STREAM_CHARS-character text chunks and a done
        chunk, a list as it is. A set `cancel` raises LlmCancelled before the next chunk."""
        self.stream_calls.append((list(messages), sampling, think, max_output_tokens))
        stream = self.streams.pop(0)
        if isinstance(stream, str):
            chunks = [
                ChatChunk(stream[i : i + STREAM_CHARS]) for i in range(0, len(stream), STREAM_CHARS)
            ]
            chunks.append(
                ChatChunk(
                    done=True,
                    tokens_in=self.tokens_in,
                    tokens_out=50,
                    seconds=0.5,
                    truncated=self.truncated,
                )
            )
        else:
            chunks = list(stream)
        return self._sent(chunks, cancel)

    @staticmethod
    def _sent(chunks: list[ChatChunk], cancel: Cancel | None) -> Iterator[ChatChunk]:
        for chunk in chunks:
            stop_if_set(cancel)
            yield chunk

    def gpu_share(self, model: str) -> float | None:
        return self.gpu

    def embed(self, model: str, texts: Sequence[str]) -> list[list[float]]:
        self.embed_calls.append(list(texts))
        return [_hash_vector(t) for t in texts]

    def installed_models(self) -> list[str]:
        return list(self.models)


def utt(uid: str, channel: int, start: int, end: int, text: str, seq: int = 0) -> Utterance:
    return Utterance(uid, "v", "m", seq, channel, None, start, end, text, (), None)
