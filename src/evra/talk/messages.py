"""What passes between a talk's rules (`evra.talk.conversation`) and the session that carries them
out: the events the rules take, and the actions they answer with. Stretches of speech, turns,
replies and background calls are numbered from 1, and everything about one carries its number."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from evra.audio.vad import SpeechSegment
from evra.store.chats import MessageState
from evra.talk.listen import ListenEvent
from evra.talk.partner import PartnerResult
from evra.talk.pieces import Piece
from evra.talk.speak import SpeechEvent

State = Literal["opening", "listening", "thinking", "speaking", "ended"]
EndReason = Literal["owner", "silence", "recording", "mic", "model", "recogniser", "closing"]
Problem = Literal["", "no_speaker", "voice", "not_caught"]
StoreResult = Literal["ok", "failed", "gone"]  # gone: the chat was deleted


# --- events, besides the listener's and the speaking queue's ---------------------------------


@dataclass(frozen=True)
class Opened:
    """The microphone is open, and the chat known. `unnamed`: no answer has named it yet."""

    unnamed: bool


@dataclass(frozen=True)
class ModelLoaded:
    """The AI model is in memory. Never told when it could not be loaded: a reply says why."""


@dataclass(frozen=True)
class EarsReady:
    """The recogniser is loaded, or (`ok` False) could not be."""

    ok: bool


@dataclass(frozen=True)
class Heard:
    stretch: int
    text: str | None  # "" for no words, None when the recogniser failed


@dataclass(frozen=True)
class Stored:
    turn: int
    result: StoreResult


@dataclass(frozen=True)
class Began:
    reply: int


@dataclass(frozen=True)
class ReplyText:
    reply: int
    text: str


@dataclass(frozen=True)
class Searching:
    """The web is searched for `reply`, or the meetings, until more of its text comes."""

    reply: int


@dataclass(frozen=True)
class ReplyDone:
    reply: int
    result: PartnerResult


@dataclass(frozen=True)
class ReplyFailed:
    reply: int
    reason: str


@dataclass(frozen=True)
class Quiet:
    """The cut of `reply` is over."""

    reply: int


@dataclass(frozen=True)
class MicClosed:
    """The microphone was told to close, and did or gave up waiting."""


@dataclass(frozen=True)
class BackgroundDone:
    number: int
    named: bool  # the chat has its name, or won't get one


@dataclass(frozen=True)
class Say:
    text: str


@dataclass(frozen=True)
class Skip:
    pass


@dataclass(frozen=True)
class Switched:
    """The owner moved the switch between General and My meetings."""


@dataclass(frozen=True)
class End:
    reason: EndReason


@dataclass(frozen=True)
class Tick:
    """The time has come (`next_at`)."""


Event = (
    ListenEvent | SpeechEvent | Opened | ModelLoaded | EarsReady | Heard | Stored | Began
    | ReplyText | Searching | ReplyDone | ReplyFailed | Quiet | MicClosed | BackgroundDone | Say
    | Skip | Switched | End | Tick
)  # fmt: skip


# --- what is to be done ----------------------------------------------------------------------


@dataclass(frozen=True)
class Mute:
    on: bool


@dataclass(frozen=True)
class CloseMic:
    """For good, and the voice with it."""


@dataclass(frozen=True)
class Transcribe:
    stretch: int
    segment: SpeechSegment


@dataclass(frozen=True)
class Store:
    """A new turn: the question, and its answer still to come."""

    turn: int
    text: str
    spoken_ms: int | None  # None: typed


@dataclass(frozen=True)
class Grow:
    turn: int
    text: str
    spoken_ms: int | None


@dataclass(frozen=True)
class Show:
    """The answer so far, `said` characters of it begun to sound; None shows it whole."""

    turn: int
    text: str
    said: int | None


@dataclass(frozen=True)
class Finish:
    turn: int
    state: MessageState
    text: str = ""
    spoken_ms: int = 0
    reason: str | None = None
    result: PartnerResult | None = None


@dataclass(frozen=True)
class Think:
    """Ask the partner for reply number `reply`, to `said`."""

    reply: int
    said: str


@dataclass(frozen=True)
class StopThinking:
    pass


@dataclass(frozen=True)
class BeginVoice:
    """Held, until `Release`."""

    reply: int


@dataclass(frozen=True)
class Speak:
    pieces: tuple[Piece, ...]
    last: bool


@dataclass(frozen=True)
class Hold:
    pass


@dataclass(frozen=True)
class Release:
    pass


@dataclass(frozen=True)
class Cut:
    reply: int


@dataclass(frozen=True)
class WarmVoice:
    pass


@dataclass(frozen=True)
class Background:
    """Name the chat (`name`), else fold a step of it if one is due; with no `question`, only
    read the chat into the model. `answer` is not stored yet."""

    number: int
    name: bool = False
    question: str = ""
    answer: str = ""


@dataclass(frozen=True)
class StopBackground:
    pass


@dataclass(frozen=True)
class Tell:
    state: State
    problem: Problem
    searching: bool = False  # the web or the meetings, for the reply under way


@dataclass(frozen=True)
class TellLevel:
    level: float


@dataclass(frozen=True)
class Over:
    """The slot is free from here on, and the window is told that the talk ended."""


@dataclass(frozen=True)
class Done:
    """Nothing more will come: every word is stored."""


Action = (
    Mute | CloseMic | Transcribe | Store | Grow | Show | Finish | Think | StopThinking
    | BeginVoice | Speak | Hold | Release | Cut | WarmVoice | Background | StopBackground
    | Tell | TellLevel | Over | Done
)  # fmt: skip
