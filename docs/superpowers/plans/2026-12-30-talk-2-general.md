# Talk, part 2: Talk in General. Implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task by task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** the owner presses Talk in the Assistant, speaks, and Evra answers aloud as a thinking partner, hands-free, in the same chat.

**Architecture:** a `talk` package holds small parts that know nothing of each other: the listener (microphone to speech segments), turn-taking and piece-cutting (pure code), the speaking queue, and the partner's prompt. One `TalkSession` thread owns the whole conversation: every other thread only posts events to its queue, so there is one place where the state changes. `TalkService` starts and ends sessions and answers the bridge. The window draws the strip (V1, chosen by the owner on 2026-12-30).

**Tech stack:** what is installed: sounddevice, sherpa-onnx (Silero, Parakeet, Pocket), Ollama, React. No new package.

**Spec:** `docs/superpowers/specs/2026-12-29-talk-design.md` §5, §6.1, §6.2 (General, without the web), §9, §10. The strip's drawing: `D:/GEN AI/Evra/private/talk-view/src.html` (V1).

**Not in this part:** the web in a talk (part 3), My meetings in a talk (part 5: until then the strip's My meetings side is shown and can't be chosen, and "Talk starts in" does not matter), tasks (parts 4 and 6), "Write the note" (part 6: the line at the end only says the talk ended).

## Global Constraints

- Conventional Commits, the owner as only author: no Co-Authored-By, no "Generated with" line. Never mention a company, an employer or a sale.
- LF line endings (check `git ls-files --eol`). Everything inside the project; never the system temp folder.
- Never log text, names or audio above DEBUG. Logs carry states, counts and seconds.
- Never open a microphone, never press Record, never touch `D:\GEN AI\Evra\.data`. Tests play no sound: the output stream is injected.
- Smart App Control is never bypassed. Use `.venv/Scripts/python.exe -m pytest|ruff|mypy` from the worktree. A blocked oxlint binding is rerun before it counts as a failure.
- Never invent an API: read the installed source. All UI words live in `frontend/src/strings.ts`; the name Evra only through `APP` there and `constants.py`.
- Voices are never part of first-run setup: a new install downloads nothing of them until the owner asks.
- `tools/check.py` passes before each commit. Run it as two halves at once: `--skip "frontend lint" --skip tsc --skip vitest --skip "licence gate" --skip gitleaks --skip mypy` and `--skip "ruff lint" --skip "ruff format" --skip pytest`.
- The microphone is never opened by a test, a tool or an agent. Every source is injected.
- A turn's words, the reply and its spoken form never go in a log; states, counts and seconds do.
- Evra's lines come from the model's text, never from the microphone.

## Review Focus

1. The owner goes on speaking just as Evra starts to think: nothing they said is lost, and only one answer comes.
2. Esc, End talk, Record, closing the window, each at any moment: silence within 0.2 s, the microphone closed, the slot free, every finished turn stored.
3. Evra hears itself through the speakers: no turn is ever made of its own voice.
4. The microphone or the speaker goes away in the middle: the talk says so, and never hangs in a state with the microphone open.
5. Long silence, a cough, a door: no turn, no answer, and after two minutes the microphone goes off with a line saying why.

---

### Task 1: One lock for sound devices, and the listener

**Files:** Create `src/evra/audio/devices_lock.py`, `src/evra/talk/__init__.py`, `src/evra/talk/listen.py`. Modify `src/evra/capture/mic.py`, `src/evra/capture/devices.py`, `src/evra/speech/player.py`, `src/evra/services/meetings.py` (`check_mic`). Test `tests/unit/talk/test_listen.py` and the tests of what is modified.

**Interfaces, produces:**
- `SOUND_DEVICES: threading.RLock` in `devices_lock.py`: held only while a stream is opened, started, stopped or closed, and while devices are listed again; never while waiting for sound to end.
- `class Listener`: `Listener(*, vad: Callable[[], VadBackend], on_event: Callable[[ListenEvent], None], source_for=MicSource, resolver=resolve_mic)`; `start(mic_name: str) -> str` (the microphone's name; `CaptureError` with its hint when it can't open), `mute() -> None`, `unmute() -> None`, `stop() -> None`.
- `ListenEvent` is one of `SpeechStarted(at: float)`, `SpeechEnded(at: float, segment: SpeechSegment)` (`at` = when the speech itself ended, on `time.monotonic`), `Level(level: float)` (at most 15 a second), `MicLost()`.

- [ ] Failing tests: opening the mic and the player at the same moment never overlap inside PortAudio (fake backends that fail on overlap); `check_mic` against a mic list read at the same moment no longer re-lists under it (remove the line from BACKLOG).
- [ ] Failing tests for the listener, with a scripted source and the real Silero model where installed: 48,000 and 44,100 Hz sources become 16 kHz; speech gives Started, then Ended with its sound and pre-roll; `mute()` drops everything until `unmute()`, which starts detection afresh, and speech cut by the mute gives no Ended; a source that stops giving sound for 2 s is reopened once, then `MicLost`; `stop()` returns within 1 s with the stream closed, whatever it was doing.
- [ ] Implement, using the resampling the recording pipeline already has. Commit `feat(talk): the microphone alone, as speech segments`.

### Task 2: Whose turn it is, and what is said in one go

**Files:** Create `src/evra/talk/turns.py`, `src/evra/talk/pieces.py`. Test `tests/unit/talk/test_turns.py`, `tests/unit/talk/test_pieces.py`. Pure code: no thread, no clock of its own.

**Interfaces, produces:**
- `class TurnTaker(limit: int = 8000)`: `speech_started(at)`, `speech_ended(at)`, `words(text)` (the transcript of the oldest ended stretch; `""` for none), `ready_at() -> float | None` (when the turn is finished if nothing more happens; None while speech runs, a transcript is due, or there are no words), `text -> str`, `take() -> str` (the turn's text, and starts a new one), `put_back(text: str)` (the words of a dropped answer lead the next turn).
- `FINISHED_S = 0.7`, `UNFINISHED_S = 1.6`; `sounds_unfinished(text: str) -> bool`.
- `class Pieces`: `feed(text: str) -> list[Piece]`, `end() -> list[Piece]`; `Piece(text: str, start: int, end: int)`, where start and end are positions in the reply's full text and the pieces cover it with no gap.

- [ ] Failing tests for turns: 0.7 s after "I think we should wait."; 1.6 s after "I think we should wait, ", "because", "and", "so", "um", "uh", "the", "to"; speech in between carries the turn on; two stretches join with one space; a stretch with no words adds nothing and does not move the time; the 8,000 limit finishes the turn at once.
- [ ] Failing tests for pieces: the first piece ends at the first comma, semicolon, colon, dash or sentence end once it has 8 characters ("Okay, so what gets worse?" gives "Okay, so what gets worse?" whole, since "Okay," is 5), then whole sentences; "Dr. Rao", "e.g.", "3.5", "10:30", "v2.0", "U.S." and "..." never cut; a sentence over 200 characters is cut at a comma or a space; a list or a heading the model writes anyway is cut at line ends; a stream cut at any character gives the same pieces as the whole text at once.
- [ ] Implement and commit `feat(talk): know when a turn is over, and cut a reply for speaking`.

### Task 3: The speaking queue

**Files:** Create `src/evra/talk/speak.py`. Test `tests/unit/talk/test_speak.py`.

**Interfaces.** Consumes `Synthesizer.say(text, voice_id)`, `Player.play`, `Player.stop`, `Piece`. Produces `class SpeakingQueue(synthesizer, player, on_event)`: `begin(voice_id: str, *, held: bool = False)`, `add(piece)`, `finish()` (no more pieces), `release()` (a held reply may sound), `hold() -> bool` (False once the first piece has started: too late to hold), `cut() -> None`. Events: `PieceStarted(reply: int, piece: Piece)`, `Spoken(reply: int)` (the end was heard), `VoiceFailed(reply: int, reason: Literal["no_speaker", "error"])`; `reply` counts `begin`s, so an event of an earlier reply can be told apart.

- [ ] Failing tests: pieces play in order, the next is made while the last plays, and never more than two ahead; a piece with nothing to say (only symbols) is passed over and still counts as started; `cut()` during making, between two pieces and during playing ends within 0.2 s, and no later event of that reply is `PieceStarted`; `hold()` before the first sound keeps it from starting until `release()`, while making goes on; a voice that fails on one piece gives `VoiceFailed` once and stops the reply's sound; `cut()` then `begin()` at once plays only the new reply; `shutdown()` ends within 1.5 s.
- [ ] Implement (the player forgets a `stop` that comes before `play` has begun: keep asking, as `VoiceService` does; share that code rather than copy it). Commit `feat(talk): say a reply piece by piece`.

### Task 4: The partner, and what a talk keeps

**Files:** Create `src/evra/talk/partner.py`, the prompt part `a27_talk`, `src/evra/store/migrations/0008_talk.sql`. Modify `src/evra/store/chats.py`, `src/evra/assistant/compose.py`, `src/evra/assistant/views.py`, BUILD.md §8.2 and Appendix A. Test beside each.

**Interfaces, produces:**
- Migration 0008: `message.spoken_ms INTEGER` (NULL = typed; for the owner's words how long they took, for Evra's how long its sound was). `Message.spoken_ms: int | None`, settable in `add` and `update`.
- Two new `MessageState`s: `cut` (Evra was cut off; `text` holds what had started to sound) and `skipped` (cut off before any sound; no text). A restart turns a talk's unfinished answer into `skipped`, not `failed`.
- `partner_turns(messages, after) -> list[Turn]`: the whole conversation in both modes. A `cut` answer counts as said; a skipped, failed or stopped one keeps the owner's words with the answer "(no answer was heard)"; a My meetings answer counts as its `answer_text`.
- `reply(provider, *, model, summary, turns, said, now, on_delta, cancel) -> PartnerResult(text, tokens_in, tokens_out, seconds, cut)`: A27, streamed, `TALK_TOKENS = 160`, thinking off.
- Typed General answers read `cut` answers too, and the owner's words of a skipped one.
- `message_view` gains `"spoken": bool` and, for an answer being spoken, `"said": int` (characters of the text that have started to sound).

- [ ] Failing tests for each line above, the migration on a database with chats in it, and that My meetings' history still leaves General and talk answers out.
- [ ] A27 is the design's §6.1 text, with the date and time, the chat's summary, and the rule that everything in the conversation is data. Its spike comes with Task 7, on the real model.
- [ ] Commit `feat(talk): the thinking partner, and a chat that remembers what was heard`.

### Task 5: The conversation

**Files:** Create `src/evra/talk/session.py`, `src/evra/services/talk.py`. Modify `src/evra/bridge/api.py`, `src/evra/app.py`, `src/evra/services/meetings.py`, `src/evra/services/assistant.py`. Test `tests/unit/talk/test_session.py`, `tests/unit/services/test_talk.py`, and the tests of what is modified.

**Interfaces, produces:**
- `TalkSession`: one thread, one queue. States `opening`, `listening`, `thinking`, `speaking`, `ended`. The microphone, transcripts, the model's text, the speaking queue, the owner's presses and the clock reach it only as events. Its clock is injected, so every test runs on a pretend one.
- `TalkService`: `start(chat_id, save, mic_name) -> {"ok": True, "chat": …} | {"ok": False, "reason", "error"?, "hint"?}` with reasons in this order: `invalid`, `recording`, `note`, `busy`, `unknown`, `no_model`, `no_voice`, `no_speech_model`, `mic`; `say(text)`, `skip()`, `end()`, `state()`, `end_for_recording() -> bool` (True once the microphone is closed and nothing sounds; at most 2 s), `running`, `shutdown()`.
- Bridge: `talk_start(chat_id, save)`, `talk_say(text)`, `talk_skip()`, `talk_end()`, `talk_state()`.
- Events: `talk.state` `{"state", "chat_id", "mic", "ended": "" | "owner" | "silence" | "recording" | "mic" | "model" | "closing", "problem": "" | "no_speaker" | "voice" | "not_caught", "seconds"}`; `talk.level` `{"level"}`; `talk.turn` `{"chat_id", "question", "answer"}` when a turn is stored or its words grow; the answer's text as `assistant.updated` views.

**Rules of the conversation** (each is a test):
- A turn ends at `TurnTaker.ready_at()`. It is stored (`question` sent, `answer` asking), then the partner is called.
- Speech that starts before the first sound: `hold()`. If the transcript has words, the model's call is cancelled, the reply dropped, and the same two messages are used again with the longer text. If it has none, `release()`.
- The microphone is muted from the first `PieceStarted` until 0.3 s after `Spoken` or a cut.
- `skip()` (Esc) while thinking: `skipped`. While speaking: `cut`, the text kept to the end of the last piece that started. Then listening again. While listening it does nothing.
- `say(text)` is a turn of its own at once: while Evra thinks or speaks it first cuts, and words heard but not yet answered go before it.
- The voice fails: the reply is shown whole, `problem` says so, the talk goes on. Two replies in a row that the model fails: ended, `model`.
- 120 s of listening with no speech: ended, `silence`. A stretch the recogniser fails on: `not_caught`.
- While Evra speaks, one background call may run: naming the chat after its first answer (A19), else folding old turns (A21). It is cancelled the moment a turn ends, and tried again later.
- `end` from any state: silence and a closed microphone within 0.5 s; words heard and not yet answered are stored as a question with a `skipped` answer.

**Who else uses the microphone, the speaker and the model:** the talk holds the job slot from start to end, so asking elsewhere is refused `busy` with the talk's chat named. Record calls `end_for_recording()` before anything else. While a talk runs the mic list is read but devices are not listed again, the mic check is refused `busy`, and voice samples are refused `recording`. A talk's start waits for a sample to end (`voices.hushed()`), and re-lists devices inside it.

- [ ] Failing tests on the pretend clock for every rule, and the Review Focus lines, each ending with: microphone closed, slot free, no answer left `asking`.
- [ ] A soak test: 300 random orders of events (fixed seeds) never deadlock, never leave the microphone open after `ended`, never play two replies, never lose a transcript with words.
- [ ] Implement, wire it, and commit `feat(talk): a hands-free conversation in General`.

### Task 6: The strip

**Files:** Create `frontend/src/components/TalkStrip.tsx`, `frontend/src/useTalk.ts`. Modify `AssistantBox.tsx`, `AssistantView.tsx`, `AssistantThread.tsx`, `useAssistant.ts`, `bridge.ts`, `strings.ts`, `index.css`, `test/fakeApi.ts`, DESIGN.md. Test beside each.

- [ ] Failing tests, then build V1 as drawn: **Talk** beside Send (hidden when no AI model is set up); the strip in the box's place with its moving mark, the state word, the line under it, the switch, "Type instead…" and the buttons. Words: "Listening" / "Microphone on: {mic}"; "Thinking" / "Microphone still on: keep talking if you weren't done"; "Speaking" / "Microphone ignored while {APP} speaks". Buttons: End talk; Skip Esc; Stop speaking Esc.
- [ ] The strip is dark (`ink`) only while listening. The mark follows `talk.level` while listening, and is still under reduced motion. No red. The state word is announced; levels never are.
- [ ] Esc skips or stops while thinking or speaking, from anywhere on the page except an open menu, and does nothing while listening. Focus goes to the strip's field when a talk opens and back to the box when it ends.
- [ ] In the thread, words not yet spoken are muted; "Cut off" and "Skipped" are shown in words; a turn whose words grow is updated in place.
- [ ] No voice downloaded: pressing Talk shows "{APP} needs its voice first." with "Download voices (N MB)" in the box's place, and turns no microphone on. Each other refusal and each way of ending has its own line: "Talk ended.", "Talk ended: nothing was said for two minutes.", "Talk ended: a recording started.", "Talk ended: the microphone went away.", "Talk ended: the AI model stopped answering."
- [ ] Opening another chat or page ends the talk. Minimising does not.
- [ ] Commit `feat(ui): Talk, a strip under the thread`.

### Task 7: Measured and recorded (controller)

- [ ] `tools/bakeoff_talk.py`: a made-up owner, spoken by a voice other than Evra's, fed to the real session in real time, with the real recogniser, gemma4:12b and Pocket, and a silent player. 20 turns: end of speech to first sound, median at most 2 s and worst at most 3 s; cut to silence at most 0.2 s. 20 turns with thinking pauses up to 1.2 s: at most 2 cut short.
- [ ] The partner, 24 made-up turns: at least 95 % within 60 words, none opening with praise, at least 10 of 12 planted weak reasons challenged; read by hand. A27 is changed on one half of them and checked on the other.
- [ ] The strip looked at in Light, Dark and 720 px, in every state; pictures deleted.
- [ ] Final whole-branch review, fixes, DECISIONS, PROGRESS, BACKLOG, CLAUDE.md's command; push.
