"""What is around the rules of a talk, made up and on a pretend clock: a microphone, a recogniser,
a voice, a store and an AI model that only do what the test tells them."""

from collections import deque
from dataclasses import dataclass, field

import numpy as np

from evra.audio.frames import SAMPLE_RATE
from evra.audio.vad import SpeechSegment
from evra.talk import messages as m
from evra.talk.conversation import Conversation
from evra.talk.listen import SpeechEnded, SpeechStarted
from evra.talk.partner import PartnerResult
from evra.talk.pieces import Piece
from evra.talk.speak import PieceStarted, Spoken, VoiceFailed

RESULT = PartnerResult("", 100, 20, 1.0, False)
FULL = PartnerResult("", 100, 160, 5.0, True)  # it ran out of room
LIVE = "asking"


@dataclass
class Row:
    question: str
    spoken_ms: int | None
    state: str = LIVE
    text: str = ""
    reason: str | None = None


@dataclass
class Voice:
    """The speaking queue's current reply."""

    reply: int
    held: bool = True
    pieces: deque[Piece] = field(default_factory=deque)
    last: bool = False
    started: bool = False


class World:
    def __init__(self, *, limit: int = 8000, unnamed: bool = False, loaded: bool = True) -> None:
        self.talk = Conversation(limit)
        self.now = 0.0
        self.actions: list[m.Action] = []
        self.back: deque[m.Event] = deque()  # what the others answer, until `settle`
        self.rows: dict[int, Row] = {}
        self.unstored: dict[int, Row] = {}
        self.texts: list[str | None] = []  # each stretch's words, by its segment's start_index
        self.voice: Voice | None = None
        self.voices_begun = 0
        self.muted = False
        self.mic_open = True
        self.thinking: int | None = None
        self.helping: m.Background | None = None
        self.over = self.done = False
        self.store_result: m.StoreResult = "ok"
        self.limit = limit
        self.hearing = self.carries_on = False  # the owner speaks; straight on from a forced cut
        self.due: dict[int, float] = {}  # stretches the recogniser has, and their seconds
        self.wordless = 0.0  # seconds of stretches without words, with no quiet between
        self.forced_at = -1.0  # when speech was last cut for running too long
        self.send(m.Opened(unnamed))
        if loaded:
            self.send(m.ModelLoaded())
            self.send(m.EarsReady(True))
        self.settle()

    # --- events --------------------------------------------------------------------------------

    def send(self, event: m.Event) -> list[m.Action]:
        if isinstance(event, SpeechStarted) and not self.muted:
            self.hearing, self.carries_on = True, event.at - self.forced_at < 0.5
        elif isinstance(event, SpeechEnded):
            self.hearing = False
            self.forced_at = event.at if len(event.segment.pcm) >= 20 * SAMPLE_RATE else -1.0
        elif isinstance(event, m.Heard):
            seconds = self.due.pop(event.stretch)
            self.wordless = self.wordless + seconds if event.text == "" else 0.0
        actions = self.talk.handle(event, self.now)
        self.actions += actions
        for action in actions:
            self._apply(action)
        if not self.hearing and not self.due:
            self.wordless = 0.0
        return actions

    def settle(self) -> None:
        while self.back:
            self.send(self.back.popleft())

    def wait(self, seconds: float) -> None:
        """Let the time pass, with a Tick whenever the rules asked for one."""
        until = self.now + seconds
        while (at := self.talk.next_at()) is not None and at <= until:
            before = self.now, self.talk.next_at()
            self.now = max(self.now, at)
            self.send(m.Tick())
            self.settle()
            assert (self.now, self.talk.next_at()) != before, "the rules ask for the same Tick"
        self.now = until

    def start_speaking(self) -> None:
        self.send(SpeechStarted(self.now))
        self.settle()

    def stop_speaking(
        self, words: str | None, *, settle: bool = True, seconds: float = 1.0
    ) -> None:
        self.texts.append(words)
        pcm = np.zeros(int(seconds * SAMPLE_RATE), dtype=np.int16)
        self.send(SpeechEnded(self.now, SpeechSegment(0, len(self.texts) - 1, pcm)))
        if settle:
            self.settle()

    def speak(self, words: str | None) -> None:
        """One second of speech, and what the recogniser made of it."""
        self.start_speaking()
        self.wait(1.0)
        self.stop_speaking(words)

    def ask(self, words: str) -> None:
        """A whole turn, up to the model being asked."""
        self.speak(words)
        self.wait(2.0)
        assert self.thinking is not None

    def model(
        self, text: str = "", *, done: bool = False, fails: str = "", full: bool = False
    ) -> None:
        reply = self.thinking
        assert reply is not None
        if text:
            self.send(m.ReplyText(reply, text))
        if fails or done:
            self.thinking = None
            self.send(
                m.ReplyFailed(reply, fails)
                if fails
                else m.ReplyDone(reply, FULL if full else RESULT)
            )
        self.settle()

    def sound(self) -> bool:
        """The voice goes on: its next piece starts, or it is through. False when it can't."""
        voice = self.voice
        if voice is None or voice.held or not (voice.pieces or voice.last):
            return False
        voice.started = True
        if voice.pieces:
            self.send(PieceStarted(voice.reply, voice.pieces.popleft()))
        else:
            self.voice = None
            self.send(Spoken(voice.reply))
        self.settle()
        return True

    def voice_fails(self, why: str = "error") -> None:
        assert self.voice is not None
        number, self.voice = self.voice.reply, None
        self.send(VoiceFailed(number, "no_speaker" if why == "no_speaker" else "error"))
        self.settle()

    def answer(self, text: str = "Yes, that is fine. Go on then.") -> None:
        """The whole reply, heard to its end."""
        self.model(text, done=True)
        while self.sound():
            pass

    # --- what the actions do ---------------------------------------------------------------------

    def _apply(self, action: m.Action) -> None:
        match action:
            case m.Mute(on):
                assert self.muted is not on, "muted twice"
                self.muted = on
                self.hearing = self.hearing and not on
            case m.CloseMic():
                self.mic_open = self.hearing = False
                self.back.append(m.MicClosed())
            case m.Transcribe(stretch, segment):
                self.due[stretch] = len(segment.pcm) / SAMPLE_RATE
                self.back.append(m.Heard(stretch, self.texts[segment.start_index]))
            case m.Store(turn, text, spoken_ms):
                assert not self.live(), "two answers under way"
                kept = self.rows if self.store_result == "ok" else self.unstored
                kept[turn] = Row(text, spoken_ms)
                self.back.append(m.Stored(turn, self.store_result))
            case m.Grow(turn, text, spoken_ms):
                row = self.rows.get(turn) or self.unstored[turn]
                row.question, row.spoken_ms = text, spoken_ms
            case m.Finish(turn, state, text, _, reason):
                if turn in self.unstored:  # tried once more
                    self.rows[turn] = self.unstored.pop(turn)
                assert self.rows[turn].state == LIVE, "finished twice"
                self.rows[turn].state = state
                self.rows[turn].text, self.rows[turn].reason = text, reason
            case m.Think(reply, said):
                assert self.thinking is None, "two calls at once"
                assert said == self.rows[max(self.rows)].question
                self.thinking = reply
            case m.StopThinking():
                self.thinking = None
            case m.BeginVoice(reply):
                assert self.voice is None, "two replies at once"
                self.voices_begun += 1
                assert reply == self.voices_begun, "counted as the queue counts"
                self.voice = Voice(reply)
                self.back.append(m.Began(reply))
            case m.Speak(pieces, last):
                if self.voice is not None:
                    self.voice.pieces += pieces
                    self.voice.last = last
            case m.Hold():
                if self.voice is not None and not self.voice.started:
                    self.voice.held = True
            case m.Release():
                full = len(self.rows[max(self.rows)].question) >= self.limit if self.rows else False
                noise = self.carries_on or self.wordless >= 20.0
                assert not self.hearing or noise or full, "let speak over the owner"
                if self.voice is not None:
                    self.voice.held = False
            case m.Cut(reply):
                self.voice = None
                self.back.append(m.Quiet(reply))
            case m.Background():
                assert self.helping is None, "two background calls"
                self.helping = action
            case m.StopBackground():
                self.helping = None
            case m.Over():
                self.over = True
            case m.Done():
                self.done = True
            case _:
                pass

    # --- looking -------------------------------------------------------------------------------

    def live(self) -> list[Row]:
        return [row for row in self.rows.values() if row.state == LIVE]

    def table(self) -> list[tuple[str, str, str]]:
        return [(row.question, row.state, row.text) for row in self.rows.values()]

    def all(self, kind: type) -> list[m.Action]:
        return [action for action in self.actions if isinstance(action, kind)]

    def closed(self) -> None:
        """What every talk comes to, however it went: ended, or ended now."""
        self.send(m.End("owner"))
        self.settle()
        assert self.talk.state == "ended"
        assert (self.mic_open, self.over, self.done) == (False, True, True)
        assert self.voice is None and self.thinking is None and self.helping is None
        assert self.live() == []
        asked = " ".join(row.question for row in self.rows.values())
        for words in self.texts:
            assert (words or "") in asked, "words were lost"
