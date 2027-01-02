"""Talk, timed from end to end: a made-up owner, spoken by another of Evra's voices, is fed to the
real talk in real time, with the real recogniser, AI model and voice, and a player with no speaker.

    uv run python tools/bakeoff_talk.py                  # both parts below, about 6 minutes
    uv run python tools/bakeoff_talk.py --only replies   # or pauses
    uv run python tools/bakeoff_talk.py --turns 5 --show # fewer turns, and what was heard and said

replies: the last loud sound of the owner's turn to Evra's first (wanted: median at most 2 s,
worst at most 3 s), then a press of Skip to the last sound (at most 0.2 s). Every fifth reply is
heard to its end, for the pauses between its pieces. pauses: turns with a pause of 0.5 to 1.2 s
in the middle; one is cut short when Evra speaks before the owner's last words can have counted
(at most 2 of 20).

No microphone and no speaker is opened, so what those add is not in the numbers. The models come
from this copy's `.data`; the chat is made up, unsaved, and its empty database is in `private/`.
Needs Ollama running. Don't run anything heavy beside it.
"""

from __future__ import annotations

import argparse
import statistics
import sys
import threading
import time
from collections.abc import Callable, Mapping
from contextlib import closing, nullcontext
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Final

import numpy as np

from evra.audio.frames import Float32Array, Int16Array
from evra.audio.ringbuffer import ChunkRing
from evra.audio.vad import silero_vad
from evra.config import LlmSettings, Settings
from evra.console import safe_console
from evra.llm.ollama import OllamaProvider
from evra.modelstore import load_catalog, load_voices
from evra.paths import REPO_ROOT, AppPaths, resolve_paths
from evra.services.slot import JobSlot
from evra.services.talk import VAD_ID, TalkService
from evra.speech.player import Player
from evra.store.chats import MemoryChats
from evra.store.db import connect
from evra.store.migrate import migrate
from evra.talk.listen import Listener, ListenEvent
from evra.talk.turns import FINISHED_S
from evra.workers.tts import TtsClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # `tools` when run as a script

from tools.bakeoff_steps import unload

RATE: Final = 24_000  # Evra's voices' own
BLOCK: Final = RATE // 100
LOUD: Final = 0.01  # of full scale: below it nobody hears a word
OWNER, EVRA = "voice-4", "voice-1"
WAIT_S: Final = 30.0
PAUSES: Final = (0.5, 0.7, 0.9, 1.05, 1.2)

REPLIES: Final = (
    "I keep putting off rewriting the pricing page.",
    "I think it's because nobody has agreed on the prices yet.",
    "What would you do first?",
    "We have three plans and customers mix up the two cheaper ones.",
    "Maybe I should just drop the middle one.",
    "About a fifth of our customers are on it.",
    "They would have to move to the big plan, and that costs twice as much.",
    "I want to quit the gym because I missed two sessions this month.",
    "Work got in the way, mostly.",
    "Should I go in the mornings instead?",
    "I am not a morning person at all.",
    "My sister wants me to help her move house on Saturday.",
    "I already said yes, but I really need the weekend to rest.",
    "How do I tell her without letting her down?",
    "She has two friends helping already.",
    "I want to learn Spanish before the summer.",
    "I tried an app last year and gave up after three weeks.",
    "It felt like a game and I never spoke to anyone.",
    "How much time should I give it every day?",
    "That sounds fair, I will start tonight.",
)
PAUSED: Final = (
    ("I was wondering whether", "we should move the launch to March."),
    ("The thing is,", "nobody has tested it on an old laptop."),
    ("I talked to the designer and", "she wants another two weeks."),
    ("We could hire someone, but", "the budget is gone until April."),
    ("My biggest worry is the", "support queue on Mondays."),
    ("I want to read more, so", "I bought four books last week."),
    ("What if we", "asked the customers first?"),
    ("The old laptop is slow because", "the disk is nearly full."),
    ("I need to call my", "landlord about the heating."),
    ("There are two ways to do it, um,", "the quick one and the right one."),
    ("I have been running every morning", "before work for a month now."),
    ("The meeting went badly", "since nobody had read the plan."),
    ("She offered me the job", "on the condition that I move."),
    ("I finished the first chapter", "and I don't like it at all."),
    ("We lost the customer", "three days before the renewal."),
    ("Can you help me decide between", "the train and the car?"),
    ("I keep thinking about", "what he said on Friday."),
    ("The plan looks good to me", "apart from the last part."),
    ("I slept badly again", "after that late coffee."),
    ("If I say no to this,", "will they ask me again?"),
)


def loud_end(pcm: Float32Array) -> int:
    """The sample after the last loud one; 0 when nothing is loud."""
    loud = np.flatnonzero(np.abs(pcm) >= LOUD)
    return int(loud[-1]) + 1 if len(loud) else 0


def joined(first: Float32Array, pause_s: float, second: Float32Array) -> Float32Array:
    """Two stretches of speech, `pause_s` from the last loud sound to the next."""
    starts = int(np.flatnonzero(np.abs(second) >= LOUD)[0])
    still = np.zeros(int(pause_s * RATE), dtype=np.float32)
    return np.concatenate([first[: loud_end(first)], still, second[starts:]])


class MadeUpMic:
    """Blocks of 10 ms in real time: faint noise, and what it is given to say."""

    name = "Made-up microphone"
    native_rate = RATE
    native_channels = 1
    latency_ns = 0
    pads_silence = False
    overflows = 0

    def __init__(self) -> None:
        self.ring = ChunkRing.for_duration(10, 0.01)
        self._noise = np.random.default_rng(7)
        self._say = np.zeros(0, dtype=np.float32)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def reopen(self) -> None: ...

    def is_active(self) -> bool:
        return self._thread.is_alive()

    def say(self, pcm: Float32Array) -> float:
        """Begin now, and give when its last loud sound will be over (time.monotonic)."""
        with self._lock:
            self._say = pcm
            return time.monotonic() + loud_end(pcm) / RATE

    def _run(self) -> None:
        due = time.monotonic()
        while not self._stop.is_set():
            with self._lock:
                said, self._say = self._say[:BLOCK], self._say[BLOCK:]
            block = self._noise.normal(0, 0.0005, BLOCK).astype(np.float32)
            block[: len(said)] += said
            due += 0.01
            time.sleep(max(0.0, due - time.monotonic()))
            self.ring.put(block.reshape(-1, 1), time.monotonic_ns())


class Ears:
    """What a speaker would have sounded: (when, which stream) of every loud block."""

    def __init__(self) -> None:
        self.loud: list[tuple[float, int]] = []
        self._streams = 0

    def stream(self, **wanted: Any) -> SilentStream:
        self._streams += 1
        return SilentStream(self, self._streams, **wanted)

    def first_after(self, at: float) -> float | None:
        return next((when for when, _ in list(self.loud) if when >= at), None)


class SilentStream:
    """An output stream that asks for its sound in real time and drops it."""

    latency = 0.0

    def __init__(self, ears: Ears, number: int, **wanted: Any) -> None:
        self._ears, self._number = ears, number
        self._frames: int = wanted["blocksize"]
        self._rate: int = wanted["samplerate"]
        self._fill: Callable[..., None] = wanted["callback"]
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def abort(self) -> None:
        self._stop.set()

    def close(self) -> None:
        self._stop.set()
        self._thread.join()

    def _run(self) -> None:
        due = time.monotonic()
        out: Int16Array = np.zeros((self._frames, 1), dtype=np.int16)
        while not self._stop.is_set():
            now = time.monotonic()
            self._fill(
                out, self._frames, SimpleNamespace(currentTime=now, outputBufferDacTime=now), 0
            )
            if np.abs(out.astype(np.int32)).max() >= LOUD * 32768:
                self._ears.loud.append((now, self._number))
            due += self._frames / self._rate
            time.sleep(max(0.0, due - time.monotonic()))


class Events:
    """What the window would have been told."""

    def __init__(self) -> None:
        self.state = ""
        self.ended = ""
        self.heard: dict[str, str] = {}  # question id -> its words
        self.said: dict[str, str] = {}  # answer id -> its words

    def emit(self, name: str, payload: Mapping[str, Any]) -> None:
        if name == "talk.state":
            self.state, self.ended = payload["state"], payload["ended"]
        elif name == "talk.turn":
            self.heard[payload["question"]["id"]] = payload["question"]["text"]
        elif name == "assistant.updated":
            self.said[payload["message"]["id"]] = payload["message"]["text"]


class BenchPaths(AppPaths):
    """A database of its own, and this copy's models."""

    @property
    def models_dir(self) -> Path:
        return resolve_paths().models_dir


@dataclass
class Bench:
    talk: TalkService
    mic: MadeUpMic
    ears: Ears
    events: Events

    def until(self, what: Callable[[], bool]) -> bool:
        end = time.monotonic() + WAIT_S
        while time.monotonic() < end and not self.events.ended:
            if what():
                return True
            time.sleep(0.002)
        return False

    def listening(self) -> bool:
        """Evra listens again, and the 0.3 s after its own voice are over."""
        ok = self.until(lambda: self.events.state == "listening")
        time.sleep(0.6)
        return ok


def spread(values: list[float]) -> str:
    return f"median {statistics.median(values):.2f} s, worst {max(values):.2f} s" if values else "-"


def last_lines(bench: Bench, show: bool, before: int) -> None:
    if show:
        heard = list(bench.events.heard.values())[before:]
        said = list(bench.events.said.values())[-1:]
        print(f"      heard: {' | '.join(heard)}\n      said:  {' '.join(said)}", flush=True)


def replies(bench: Bench, clips: list[Float32Array], show: bool) -> None:
    waits: list[float] = []
    cuts: list[float] = []
    gaps: list[float] = []
    for number, clip in enumerate(clips, 1):
        if not bench.listening():
            break
        before = len(bench.events.heard)
        over = bench.mic.say(clip)
        if not bench.until(lambda over=over: bench.ears.first_after(over) is not None):  # type: ignore[misc]
            print(f"  {number:2}  no answer", flush=True)
            continue
        first = bench.ears.first_after(over)
        assert first is not None
        waits.append(first - over)
        if number % 5 == 0:
            bench.until(lambda: bench.events.state == "listening")
            loud = [each for each in bench.ears.loud if each[0] >= over]
            gaps += [b[0] - a[0] for a, b in pairwise(loud) if a[1] != b[1]]
        else:
            time.sleep(0.5)
            pressed = time.monotonic()
            if bench.talk.skip()["ok"]:
                time.sleep(0.5)
                cuts.append(max(0.0, bench.ears.loud[-1][0] - pressed))
        print(f"  {number:2}  first sound after {waits[-1]:.2f} s", flush=True)
        last_lines(bench, show, before)
    print(f"replies: {len(waits)} of {len(clips)} answered; first sound: {spread(waits)}")
    print(f"         skip to silence: {spread(cuts)}; between pieces: {spread(gaps)}", flush=True)


def pauses(bench: Bench, clips: list[tuple[float, Float32Array]], show: bool) -> None:
    waits: list[float] = []
    short = 0
    for number, (pause_s, clip) in enumerate(clips, 1):
        if not bench.listening():
            break
        before, began = len(bench.events.heard), time.monotonic()
        over = bench.mic.say(clip)
        spoke = bench.until(lambda began=began: bench.ears.first_after(began) is not None)  # type: ignore[misc]
        first = bench.ears.first_after(began)
        cut_short = first is not None and first < over + FINISHED_S
        short += cut_short
        if first is not None and not cut_short:
            waits.append(first - over)
        told = "CUT SHORT" if cut_short else f"{waits[-1]:.2f} s" if spoke else "no answer"
        print(f"  {number:2}  pause {pause_s:.2f} s: {told}", flush=True)
        time.sleep(max(0.0, over - time.monotonic()) + 0.3)
        bench.talk.skip()
        last_lines(bench, show, before)
    print(f"pauses: {short} of {len(clips)} cut short; first sound: {spread(waits)}", flush=True)


def main() -> int:
    safe_console()
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--model", default=LlmSettings().model)
    parser.add_argument("--only", choices=["replies", "pauses"])
    parser.add_argument("--turns", type=int, default=20)
    parser.add_argument("--show", action="store_true", help="print what was heard and said")
    args = parser.parse_args()

    root = REPO_ROOT / "private" / "scratch" / "talk"
    paths = BenchPaths.under(root)
    paths.data_dir.mkdir(parents=True, exist_ok=True)
    with closing(connect(paths.db_path)) as conn:
        migrate(conn)
    settings = Settings(llm=LlmSettings(model=args.model))
    vad_model = load_catalog()[VAD_ID].directory(paths.models_dir) / "silero_vad.onnx"
    voice = TtsClient.for_models(paths.models_dir, load_voices())

    def spoken(text: str) -> Float32Array:
        return voice.say(text, OWNER).samples.astype(np.float32) / np.float32(32768)

    def bench() -> Bench:
        mic, ears, events, slot = MadeUpMic(), Ears(), Events(), JobSlot()

        def microphone(on_event: Callable[[ListenEvent], None]) -> Listener:
            return Listener(
                vad=lambda: silero_vad(vad_model),
                on_event=on_event,
                source_for=lambda _: mic,
                resolver=lambda _: None,
            )

        talk = TalkService(
            paths=paths,
            settings=lambda: settings,
            emit=events.emit,
            slot=slot,
            memory=MemoryChats(),
            take=lambda: None if slot.take() else {"ok": False, "reason": "busy"},
            note_busy=lambda: False,
            opening=lambda: nullcontext(""),
            voice_ready=lambda: True,
            voice_id=lambda: EVRA,
            voice=voice,
            provider_factory=OllamaProvider,
            microphone=microphone,
            player=lambda: Player(ears.stream),
        )
        return Bench(talk, mic, ears, events)

    def run(what: Callable[[Bench], None]) -> bool:
        each = bench()
        began = time.monotonic()
        started = each.talk.start(None, True, "")  # kept, so that tasks are looked for too
        if not started["ok"]:
            print(f"the talk did not start: {started['reason']}")
            return False
        print(f"talk open after {time.monotonic() - began:.2f} s", flush=True)
        try:
            what(each)
        finally:
            if each.events.ended:
                print(f"the talk ended by itself: {each.events.ended}")
            each.talk.end()
            each.talk.shutdown()
        return True

    provider = OllamaProvider(settings.llm)
    try:
        ok = True
        if args.only != "pauses":
            said = [spoken(text) for text in REPLIES[: args.turns]]
            unload(provider, args.model)  # so the first turn meets a cold model
            ok = run(lambda each: replies(each, said, args.show))
        if ok and args.only != "replies":
            paused = [
                (pause := PAUSES[n % len(PAUSES)], joined(spoken(first), pause, spoken(rest)))
                for n, (first, rest) in enumerate(PAUSED[: args.turns])
            ]
            ok = run(lambda each: pauses(each, paused, args.show))
        return 0 if ok else 1
    finally:
        unload(provider, args.model)
        voice.stop()


if __name__ == "__main__":
    sys.exit(main())
