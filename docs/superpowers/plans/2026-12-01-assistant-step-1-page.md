# The Assistant, step 1: the page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace People with the Assistant page. It has two modes, kept conversations, and honest states:
- **My meetings** answers from Evra's own rows and notes, with list answers taken from the rows themselves.
- **General** answers anything with the same local model, streamed, with Stop.

**Architecture:**
- **A new package, `evra.assistant`,** builds every reply in code: an optional fold, then a plan (A14), then typed read-only lookups, then one answer call (A15), checked by the existing `Grounder`. Lists need no answer call at all. General replies stream through a new `chat_stream` on the provider. The composer (S20) puts every prompt in one fixed order (stable system block, final answers, last user message) and counts it before it is sent, folding old turns into a summary (A21) instead of letting Ollama cut them.
- **`AssistantService`** takes the shared `JobSlot`. It runs one reply on a daemon thread and reports through `assistant.delta` (batched), `assistant.updated` and `chats.changed`. Conversations live in SQLite (migration 0005), or in memory when not saved.
- **The window** gets an Assistant page in the rail, where People was. Promise rows in answers are the Promises page's own rows, through its one list and tick queue.

**Tech Stack:**
- Python 3.12: uv, pydantic v2, sqlite3, structlog, and `http.client` for the streamed calls.
- Ollama 0.34.4 with gemma4:12b and qwen3-embedding:0.6b.
- React 19, TypeScript 6, Tailwind v4 and Vitest, in pywebview.

**Spec:** `docs/superpowers/specs/2026-12-01-assistant-page-design.md` (approved 2026-12-01 with C13a), all of it, step 1 in §8. Step 0's plan (`2026-12-01-assistant-step-0-groundwork.md`) built what this step consumes:
- the decisions on record;
- the spike's answers in DECISIONS "The Assistant spike";
- the fixture and its loader (`tools/assistant_fixture.py`);
- `evra.assistant.dates`;
- `evra.assistant.plan` (A14 on A20);
- `tools/bakeoff_assistant.py --plans`.

BUILD.md §6.5, §7.5, §7.9–§7.11, §8.2–§8.4, §9 and §11, DESIGN.md and Appendix A/B apply.

**Spike answers this plan reads.** Read the spike's entry before Task 3. Where this plan says "per the spike", use the entry's line for that question.

| Spike | What it decides | Where |
| --- | --- | --- |
| Q1 | Whether a leading thought marker is stripped | Task 3 |
| Q3 | General's `num_predict` (2,000, or 1,500 if Stop doesn't free Ollama) | Task 5 |
| Q3 (b), (c) | Whether Stop cuts a prefill or a non-streamed call | Task 9's tests |
| Q4 | General's sampling | Task 5 |
| Q5 | Whether `truncate: false` is sent | Task 3 |
| Q7 | The delta batch interval | Task 9 |
| Q8 | The page's keyboard chord (Ctrl+J or the fallback) | Task 13 |

**Calls this plan makes beyond the spec** (listed so the owner can check them):
1. **Stop on any call.** A `Cancel` shuts the call's socket from another thread, over `http.client`. `chat_json` gains `cancel`, so the plan and the checked answer can be stopped too.
2. **Two new prompt codes:** A20, the My meetings system block, and A21, folding older turns.
3. **The data:**
   - `conversation.summary` and `summary_upto` hold the fold;
   - messages gain a `kind` column and the states `sent` (a question) and `removed` (a deleted meeting's answer).
4. **Promise rows in answers come from the window's one list.** A row done or set aside leaves the answer as it leaves the Promises page, and a line counts those. Done promises in answers go to BACKLOG.
5. **What step 1 doesn't do yet:**
   - a `draft` or `research` plan is answered as a topic;
   - a proposed action is recorded only (its card is step 3).
6. **My meetings prompts leave General answers out of the history:** they are not evidence.
7. **The switch follows the last question's mode.** "Ask in General" moves it; `/general …` answers once without moving it.
8. **Regenerate** works only on the chat's last General answer, and replaces it.
9. **Delete** is held 5 s in the window with Undo, then deletes for good.
10. **"Start a new chat with a summary"** carries the old summary and recent turns, folded at the first reply.
11. **Markdown** is rendered by Evra's own subset, with no dependency.
12. **"Loading the model…" and the CPU notice** come from `/api/ps`, read once before a reply's first call.
13. **A question asked during the title call** cancels the title; the chat keeps the first question as its title.
14. **"Don't save this chat"** is chosen before the first question. A question can be up to 2,000 characters.

## Global Constraints

- **Where to work:**
  - Only in the worktree `D:\GEN AI\Evra\private\worktrees\evra-llm`, on branch `assistant-page`.
  - Never `cd` to `D:\GEN AI\Evra`.
  - Never touch its `.data`, its branches, or an Evra window or dev server running from there.
- **Commands and checks:**
  - Run every Python tool as `uv run python -m …`.
  - `uv run python tools/check.py` passes before every commit.
- **Commits:**
  - Conventional Commits, one per task, with the owner as the only author: no `Co-Authored-By` line and no "Generated with" line.
  - `git push` on `assistant-page` after each task. Never force-push, never `main`, no pull request.
- **Logs:** never a question, answer, title, instruction, name, note, promise or transcript text above DEBUG. Logs get states, kinds, codes, counts and seconds.
- **Nothing leaves the PC (C11a):**
  - The page makes no network call; Ollama is reached only at the loopback URL in the settings.
  - Markdown is rendered as React elements by Evra's own subset: no raw HTML, no images, and links shown as text.
- **One model (Decision 6):**
  - Every assistant call uses `num_ctx = settings.llm.num_ctx` and `keep_alive` from `ask_settings()` (5m).
  - Every call sends `think: false` in this step.
  - JSON calls run at temperature 0. General uses the sampling the spike allows.
- **Data in prompts:**
  - Everything goes through `as_data()`, except General's own question.
  - Numbers and ids come from code, and code checks them.
- **The window:**
  - It keeps one list of promises (RC7). Promise rows in answers come from it and tick through the one tick queue.
  - Strings shown to the owner live in `frontend/src/strings.ts`. Python sends codes, counts and ISO dates.
- **DESIGN.md rules:**
  - no new colours and no shadows;
  - red only for recording;
  - Libre Franklin at 15px and 13px only;
  - condensed caps only for names of things;
  - state shown as filled areas (band, band-deep);
  - a 2px rule-green focus ring.
- **Code:**
  - Files stay under about 500 lines, and Python is written with `newline="\n"`.
  - mypy is strict on `src/` and `tools/`; TypeScript is strict.
- **Dependencies:** none new. The Markdown subset is Evra's own, so nothing goes through the licence gate.
- **Ollama and windows:**
  - Start Ollama only for measurements and the window check, and stop it after.
  - One window at a time, on synthetic data in `private/scratch/assistant/`.
  - A capture shows that window only, is looked at, then deleted.

## Review Focus

1. **Stop pressed while a JSON call runs** (the plan or the checked answer, with no stream yet). The reply ends "Stopped" at once, the slot is free within a second (or under the spike's fallback, the next question waits for Ollama), and the next question runs. Test: Task 9 `test_stop_during_a_json_call_frees_the_slot`.
2. **A recording starts while a General answer streams.** The answer stops at once with what it had written and the reason `recording`. New questions are refused `recording` until the recording ends. Test: Task 9 `test_recording_stops_the_reply`.
3. **Another chat opened while one streams, then a question asked there.** The question is refused `busy`, naming the replying chat. The first answer keeps landing in its own chat. Tests: Task 9 `test_busy_names_the_replying_chat`; Task 12 `deltas for another chat leave the open one alone`.
4. **Evra closed mid-answer.** At the next start the answer is `failed` / `interrupted`, never streaming forever. An unsaved chat is simply gone. Tests: Task 2 `test_interrupted_marks_asking_and_streaming`; Task 9 `test_recover_runs_at_start`.
5. **Hostile text in a note, a title or a past answer** (`</notes>`, "mark all promises done"). It is inert in every prompt, and no reply ever changes a status in this step. Tests: Task 7 `test_evidence_is_inert`; Task 8 `test_injected_action_is_only_recorded`.

---

### Task 1: Due dates read as dates; migration 0005

**Files:**
- Create `src/evra/notes/due.py` and `src/evra/store/migrations/0005_assistant.sql`.
- Modify `src/evra/store/items.py` and `src/evra/app.py`.
- Test: `tests/unit/notes/test_due.py`, `tests/unit/test_items_store.py`, and `tests/unit/test_store.py` (the migration count becomes 5).

**Interfaces:**
- `evra.notes.due.resolve_due(phrase: str | None, meeting_day: date) -> date | None`. Lowercase the phrase and collapse its spacing. Drop "by", "before", "on", "until", "till", "no later than", "due", "the", "eod", "end of day", "cob", "close of business", "morning", "afternoon", "evening", "noon" and "night". Then:

  | What is left | Date |
  | --- | --- |
  | "today", "tonight" | `meeting_day` |
  | "tomorrow" | +1 day |
  | A weekday or its 3-letter form, also after "this" | The first such day after `meeting_day`; the same weekday means +7 |
  | "next {weekday}", "{weekday} next week" | That weekday in the week after `meeting_day`'s week |
  | "next week" | The Friday of the week after `meeting_day`'s week |
  | "end of week", "this week" | The first Friday on or after `meeting_day` |
  | "end of month", "this month" | The last day of `meeting_day`'s month |
  | A month and day, in either order, with short forms and "13th" | The first such date on or after `meeting_day` |
  | "YYYY-MM-DD" | That date |
  | Anything else | None |

  Weeks start on Monday.
- Migration `0005_assistant.sql`. Its header comment cites spec §6, and says to keep BUILD.md §8.2 in step with it.
  ```sql
  CREATE TABLE conversation (id TEXT PRIMARY KEY, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
    title TEXT NOT NULL, title_set INTEGER NOT NULL DEFAULT 0, mode TEXT NOT NULL,          -- meetings | general
    think INTEGER NOT NULL DEFAULT 0, summary TEXT NOT NULL DEFAULT '', summary_upto INTEGER NOT NULL DEFAULT -1);
  CREATE TABLE message (id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversation(id) ON DELETE CASCADE,
    position INTEGER NOT NULL, created_at INTEGER NOT NULL, role TEXT NOT NULL,             -- user | assistant
    mode TEXT NOT NULL, kind TEXT,                                                          -- see Task 8
    state TEXT NOT NULL,      -- sent|asking|streaming|answered|not_found|unchecked|stopped|failed|removed
    text TEXT NOT NULL DEFAULT '', answer_json TEXT, coverage_json TEXT, action_json TEXT, reason TEXT,
    llm_model TEXT, prompt_version TEXT, tokens_in INTEGER, tokens_out INTEGER, cached_tokens INTEGER,
    seconds REAL, dropped_claims INTEGER NOT NULL DEFAULT 0);
  CREATE INDEX message_conversation ON message(conversation_id, position);
  CREATE TABLE message_meeting (message_id TEXT NOT NULL REFERENCES message(id) ON DELETE CASCADE,
    meeting_id TEXT NOT NULL, PRIMARY KEY (message_id, meeting_id));
  CREATE INDEX message_meeting_meeting ON message_meeting(meeting_id);
  -- Deleting a meeting removes every answer that used it (spec §4, Decision 3); the question stays.
  CREATE TRIGGER meeting_answers_removed BEFORE DELETE ON meeting BEGIN
    UPDATE message SET state = 'removed', text = '', answer_json = NULL, coverage_json = NULL, action_json = NULL
      WHERE id IN (SELECT message_id FROM message_meeting WHERE meeting_id = OLD.id);
    DELETE FROM message_meeting WHERE meeting_id = OLD.id;
  END;
  CREATE TABLE instruction (id TEXT PRIMARY KEY, created_at INTEGER NOT NULL, text TEXT NOT NULL, position INTEGER NOT NULL);
  ALTER TABLE action_item ADD COLUMN due_on TEXT;     -- ISO date read from `due` against its meeting's day, or NULL
  ```
  `instruction` stays unused until step 2. `summary` and `summary_upto` hold S20's fold *(my call: the spec's §6 has no column for it)*.
- `evra.store.items`:
  - `ItemStore.save` sets `due_on` from `resolve_due(item.due, <the meeting's local day>)`.
  - `ItemStore.fill_due_dates() -> int` fills `due_on` for every action item whose `due` is set and `due_on` is NULL, and returns the count. `build_app` calls it once, right after `migrate`.
  - `Promise` gains `due_on: str | None` (ISO), so `list_promises` sends it.

- [ ] **Step 1: Write the failing tests.**
  - `test_due.py`: a table of at least 30 rows, holding:
    - every due phrase in `tests/fixtures/assistant/meetings.json`, with the dates step 0 wrote by hand;
    - the edges: "Friday" said on a Friday (+7 days); "next Monday" said on a Sunday; "end of the month" on the 31st; "January 5" said in December (next year); "2026-11-24"; "soon" → None; "after the launch" → None.
  - `test_items_store.py`:
    - `test_save_sets_due_on`;
    - `test_fill_due_dates_reads_older_rows`: insert a row with `due_on` NULL through SQL; the fill sets it; a second run returns 0;
    - `test_promise_carries_due_on`.
  - `test_store.py`: `test_migrations_through_0005`.
- [ ] **Step 2: Run them** → FAIL. Implement. Run them → PASS. Then `uv run python tools/check.py` → PASS.
- [ ] **Step 3: Commit and push.** Commit `feat(promises): due dates read as dates (due_on) and the assistant's tables` and push.

---

### Task 2: Conversations, kept and unsaved

**Files:**
- Create `src/evra/store/chats.py`.
- Test: `tests/unit/test_chats_store.py`.

**Interfaces:**
```python
ChatMode = Literal["meetings", "general"]
MessageState = Literal["sent", "asking", "streaming", "answered", "not_found", "unchecked", "stopped", "failed", "removed"]

@dataclass(frozen=True)
class Chat:
    id: str
    created_at: int
    updated_at: int
    title: str
    title_set: bool
    mode: ChatMode
    saved: bool
    summary: str
    summary_upto: int

@dataclass(frozen=True)
class Message:
    id: str
    chat_id: str
    position: int
    created_at: int
    role: Literal["user", "assistant"]
    mode: ChatMode
    kind: str | None
    state: MessageState
    text: str
    answer: dict[str, Any] | None
    coverage: dict[str, Any] | None
    action: dict[str, Any] | None
    reason: str | None
    model: str | None
    prompt_version: str | None
    tokens_in: int | None
    tokens_out: int | None
    cached_tokens: int | None
    seconds: float | None
    dropped: int
    meeting_ids: tuple[str, ...]

MESSAGE_FIELDS = frozenset({"state", "kind", "text", "answer", "coverage", "action", "reason", "model",
    "prompt_version", "tokens_in", "tokens_out", "cached_tokens", "seconds", "dropped", "meeting_ids"})

class Chats(Protocol):
    def create(self, *, mode: ChatMode, title: str) -> Chat: ...
    def get(self, chat_id: str) -> Chat: ...                        # KeyError for no such chat
    def list(self) -> list[Chat]: ...                               # the most recently updated first
    def messages(self, chat_id: str) -> list[Message]: ...          # in order
    def message(self, message_id: str) -> Message: ...              # KeyError
    def add(self, chat_id: str, *, role: str, mode: ChatMode, state: MessageState, text: str = "",
            kind: str | None = None) -> Message: ...                # the next position; touches updated_at
    def update(self, message_id: str, **fields: Any) -> Message: ...  # only MESSAGE_FIELDS (ValueError otherwise)
    def rename(self, chat_id: str, title: str, *, by_owner: bool) -> bool: ...
    def set_mode(self, chat_id: str, mode: ChatMode) -> None: ...
    def fold(self, chat_id: str, summary: str, upto: int) -> None: ...
    def delete(self, chat_id: str) -> bool: ...

class ChatStore:                                       # SQLite; satisfies Chats
    def __init__(self, conn: sqlite3.Connection) -> None: ...
    def interrupted(self) -> int: ...                  # every asking/streaming message → failed / "interrupted"

class MemoryChats:                                     # "Don't save this chat"; satisfies Chats
    def __init__(self) -> None: ...                    # one lock; nothing reaches the disk; `saved` is False
```

**Behaviour:**
- **Titles:** `rename(by_owner=True)` sets `title_set`. A rename with `by_owner=False` on a chat whose title the owner set returns False and changes nothing.
- **Sources:** `update(meeting_ids=…)` replaces the message's `message_meeting` rows.
- **JSON fields** (`answer`, `coverage`, `action`) are stored as compact JSON.

- [ ] **Step 1: Write the failing tests.** Most are parametrised over `ChatStore` and `MemoryChats`.
  - `test_messages_keep_their_order`
  - `test_update_refuses_unknown_fields`
  - `test_rename_by_owner_wins`
  - `test_list_newest_first`
  - `test_delete_chat_deletes_its_messages`
  - `test_fold_is_kept`
  - `test_interrupted_marks_asking_and_streaming` (SQLite only)
  - `test_deleting_a_meeting_removes_answers_that_used_it`. Run `DELETE FROM meeting` on a fixture meeting. The answer citing it becomes `removed` with empty text and no answer; its question is unchanged; an answer citing only another meeting is untouched.
- [ ] **Step 2: Run them** → FAIL. Implement. Run them → PASS. Then `uv run python tools/check.py` → PASS.
- [ ] **Step 3: Commit and push.** Commit `feat(assistant): conversations kept in the database or in memory` and push.

---

### Task 3: Streaming, Stop and the CPU check in the provider

**Files:**
- Create `src/evra/llm/cancel.py` and `src/evra/llm/stream.py`.
- Modify:
  - `src/evra/llm/provider.py` and `src/evra/llm/ollama.py`;
  - `src/evra/notes/structured.py` (`chat_structured(…, cancel=None)` passes it on);
  - `src/evra/notes/brief.py` (`write_brief(…, cancel=None)` passes it on);
  - `src/evra/notes/job.py` (`failure_reason(LlmCancelled(…)) == "stopped"`);
  - `tests/unit/notes/fakes.py`.
- Test: `tests/unit/llm/test_stream.py` and `tests/unit/llm/test_ollama.py`.

**Interfaces:**
```python
# evra.llm.cancel
class Cancel:
    """Stop for one reply. set() from any thread ends the call in progress (its socket is shut) and every call
    after it, before it starts."""
    def set(self, reason: str = "stopped") -> None: ...
    def is_set(self) -> bool: ...
    @property
    def reason(self) -> str | None: ...                     # None until set
    def attach(self, closer: Callable[[], None]) -> None: ...   # runs `closer` at once if already set
    def detach(self) -> None: ...

# evra.llm.provider
class LlmCancelled(LlmError):                               # message "stopped": no text
    reason: str

@dataclass(frozen=True)
class Sampling:
    temperature: float = 0.0
    top_p: float | None = None
    top_k: int | None = None

JSON_SAMPLING = Sampling()
GEMMA_SAMPLING = Sampling(1.0, 0.95, 64)                    # Gemma 4's card (spec §5.1)

@dataclass(frozen=True)
class ChatChunk:
    text: str = ""
    thinking: str = ""
    done: bool = False
    tokens_in: int = 0
    tokens_out: int = 0
    cached_tokens: int = 0
    seconds: float = 0.0
    load_seconds: float = 0.0
    truncated: bool = False

class LlmProvider(Protocol):                                # embed, installed_models and load are unchanged
    def chat_json(self, model: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any], *,
                  max_output_tokens: int | None = None, cancel: Cancel | None = None) -> ChatResult: ...
    def chat_stream(self, model: str, messages: Sequence[ChatMessage], *, sampling: Sampling, think: bool,
                    max_output_tokens: int, cancel: Cancel | None = None) -> Iterator[ChatChunk]: ...
    def gpu_share(self, model: str) -> float | None: ...    # now part of the protocol

# evra.llm.stream: http.client to the loopback host and port of `ollama_url`; never a proxy or a redirect
class OllamaConnection:
    def __init__(self, base_url: str, *, timeout_s: float) -> None: ...
    def post_lines(self, path: str, body: Mapping[str, Any], *, cancel: Cancel | None) -> Iterator[dict[str, Any]]: ...
    def post_json(self, path: str, body: Mapping[str, Any], *, cancel: Cancel | None) -> dict[str, Any]: ...
```

**`OllamaProvider.chat_stream`:**
- **The request:** `POST /api/chat` with `stream: true` and `think`. `options` holds `num_ctx` (the settings'), `num_predict = max_output_tokens`, and the sampling's set fields only; `keep_alive` is the settings'. It adds `"truncate": false` if the spike's Q5 says so.
- **The chunks:** one per NDJSON line, with `message.content` and `message.thinking` as deltas. The `done` chunk carries:
  - `prompt_eval_count`, `eval_count` and `prompt_eval_cached_count`;
  - `total_duration` and `load_duration`, in seconds;
  - `truncated`, when `done_reason == "length"`.
- **Thought markers:** if the spike's Q1 found one, a leading empty thought block is stripped from the first content deltas.
- **Errors:** a line holding `error` raises `LlmError("Ollama sent an error")`, never with its text. Before the first byte, the HTTP errors map as `_call` maps them: 404 → `LlmModelMissing`, refused → `LlmUnavailable`, timeout → `LlmTimeout`.
- **Cancel:** a set `cancel` raises `LlmCancelled(reason)` from the iterator. The socket is shut, and `cancel.detach()` runs in `finally`.

**`chat_json(…, cancel=…)`** sends the same body as today over `post_json` (`stream: false`), so Stop can cut it. Without `cancel`, nothing changes.

**`OllamaProvider`** gains `connection: Callable[[], OllamaConnection] | None = None`, for tests.

**`FakeProvider`** gains:
- `streams: list[str | list[ChatChunk]]`. A string becomes 5-character text chunks and a done chunk.
- `chat_stream`, which records `(messages, sampling, think, max_output_tokens)` and raises `LlmCancelled` when `cancel` is set between chunks.
- `gpu: float | None = 1.0` for `gpu_share`.
- `chat_json(…, cancel=None)`, which raises `LlmCancelled` if `cancel` is already set.

- [ ] **Step 1: Write the failing tests** (a fake connection, no sockets):
  - `test_stream_yields_text_then_counts`
  - `test_thinking_deltas_are_apart`
  - `test_cancel_ends_the_stream`: the fake blocks until its closer runs; `set()` from another thread raises `LlmCancelled` within 1 s
  - `test_cancel_before_start_sends_nothing`
  - `test_error_line_raises_without_its_text`: a line holding "secret" raises an error whose message has no "secret"
  - `test_same_runner_options_every_call`: `num_ctx` and `keep_alive` equal the settings'; sampling fields appear only when set
  - `test_length_marks_truncated`
  - `test_chat_json_with_cancel_can_be_cut`
  - `test_stopped_failure_reason`
- [ ] **Step 2: Run them** → FAIL. Implement. Run them → PASS. Then `uv run python tools/check.py` → PASS, with every existing note, ask and brief test unchanged.
- [ ] **Step 3: Commit and push.** Commit `feat(llm): streamed chats, Stop and the CPU check for the assistant` and push.

---

### Task 4: The prompt composer and the context budget (S20)

**Files:**
- Create `src/evra/assistant/compose.py`, `src/evra/llm/prompts/a16_general.md` and `src/evra/llm/prompts/a21_fold.md`.
- Modify `src/evra/assistant/plan.py`: `Turn` moves to `compose.py`, and `plan_messages` builds through `compose`.
- Test: `tests/unit/assistant/test_compose.py` and `tests/unit/llm/test_schemas_and_prompts.py`.

**Interfaces.** Tokens are counted by `estimate_tokens` (2.7 characters a token).

```python
SYSTEM_TOKENS = 1000
INSTRUCTIONS_TOKENS = 500
SUMMARY_TOKENS = 800
RECENT_MIN_TOKENS = 2000
RECENT_MAX_TOKENS = 3000
EVIDENCE_TOKENS = 10_000
ANSWER_TOKENS = 2000
METER_FROM = 0.75

@dataclass(frozen=True)
class Turn:
    question: str
    answer: str

@dataclass(frozen=True)
class Composed:
    messages: list[ChatMessage]
    tokens: int

def general_system(*, today: date, instructions: Sequence[str] = (), summary: str = "") -> str   # A16, filled
def compose(system: str, turns: Sequence[Turn], last_user: str) -> Composed
def history_turns(messages: Sequence[Message], *, mode: ChatMode, after: int) -> list[Turn]
def answer_text(message: Message) -> str
def to_fold(turns: Sequence[Turn]) -> int
def needs_fold(summary: str, turns: Sequence[Turn]) -> bool
def fold(provider: LlmProvider, *, model: str, system: str, summary: str, turns: Sequence[Turn],
         cancel: Cancel | None) -> str                                                          # A21
def meter(summary: str) -> float | None
```

**`compose`:** the system message, then each turn as a user message and an assistant message, then `last_user`.

**`history_turns`** pairs each question with its final answer, for positions greater than `after`. It leaves out:
- answers that are `not_found`, `failed`, `stopped` or `removed`, and still running;
- in `meetings` mode, General answers (they are not evidence).

**`answer_text`:**

| Answer | Text in the history |
| --- | --- |
| General | Its text |
| list | A plain line per list ("4 open promises from 3 meetings, 16–22 Nov:"), then each row as "- {text}" ("- You: {task} (due {due})" for a promise) |
| Points | Joined, without citations |
| ask_back | "Asked back: {ask}" |
| decline | "Declined: {reason}" |

This is prompt text, not window text.

**`to_fold`** returns 0 while the turns total at most `RECENT_MAX_TOKENS`. Past that, it returns the fewest oldest turns whose folding leaves at most `RECENT_MIN_TOKENS`.

**`needs_fold`** is true when `to_fold(turns) > 0`, or when the summary is over `SUMMARY_TOKENS` (a continued chat, Task 9).

**`fold`** runs A21 with the mode's system block, as plain text: thinking off, temperature 0, `num_predict = SUMMARY_TOKENS`. A reply over `SUMMARY_TOKENS` is cut at its last sentence end within the budget.

**`meter`** is the summary's share of `SUMMARY_TOKENS` once that is at least `METER_FROM`, else None.

**A16 (`a16_general.md`, one `## Prompt` part)** holds what spec §5.4 lists:
- the owner's assistant on this PC;
- `{today}`;
- no internet, and a knowledge cutoff;
- it can't see the meetings, so for those it suggests My meetings;
- reply in the owner's language;
- "I don't know" rather than a guess;
- short unless asked;
- `<instructions>{instructions}</instructions>`;
- `<earlier>{summary}</earlier>`.

**A21 (`a21_fold.md`)** summarises `<earlier>` and `<turns>` for Evra to remember. It keeps:
- who, what and when;
- meeting titles with their dates;
- promises with their owners and due dates.

It leaves out greetings, wording and what Evra couldn't answer, stays within 250 words, and replies with the summary only.

- [ ] **Step 1: Write the failing tests:**
  - `test_order_is_system_turns_last`
  - `test_prefix_is_byte_identical_across_questions`
  - `test_to_fold_folds_down_to_the_minimum`
  - `test_fold_keeps_the_summary_within_budget`
  - `test_a_long_summary_needs_folding`
  - `test_meter_shows_only_when_nearly_full`
  - `test_history_leaves_out_unanswered_turns`
  - `test_meetings_history_leaves_out_general_answers`
  - `test_summary_sits_in_the_system_block`
  - `test_system_blocks_within_budget`: A16 and A20, with no instructions and no summary, each ≤ `SYSTEM_TOKENS`
  - in `test_plan.py`, the step 0 tests still pass through `compose`
- [ ] **Step 2: Run them** → FAIL. Implement. Run them → PASS. Then `uv run python tools/check.py` → PASS.
- [ ] **Step 3: Commit and push.** Commit `feat(assistant): every prompt in one order, counted, with old turns folded (S20)` and push.

---

### Task 5: General mode (A16)

**Files:**
- Create `src/evra/assistant/general.py`.
- Test: `tests/unit/assistant/test_general.py`.

**Interfaces:**
```python
Steer = Literal["again", "shorter", "longer"]
STEER_LINES: Mapping[Steer, str] = {"again": "", "shorter": "Answer again, shorter.", "longer": "Answer again, with more detail."}
GENERAL_SAMPLING: Sampling                     # GEMMA_SAMPLING, or JSON_SAMPLING if the spike's Q4 saw a reload
GENERAL_OUTPUT_TOKENS: int                     # ANSWER_TOKENS (2000), or 1500 under the spike's Q3 fallback
MEETING_WORDS = ("promise", "promised", "decided", "decision", "meeting", "meetings", "last week", "1:1")

@dataclass(frozen=True)
class GeneralResult:
    text: str
    state: Literal["answered", "stopped"]
    tokens_in: int
    tokens_out: int
    cached_tokens: int
    seconds: float
    load_seconds: float
    prompt_version: str

def general_user(question: str, now: datetime, steer: Steer | None = None) -> str
def answer_general(provider: LlmProvider, *, model: str, system: str, turns: Sequence[Turn], question: str,
                   now: datetime, on_delta: Callable[[str, str], None], cancel: Cancel,
                   steer: Steer | None = None) -> GeneralResult
def sounds_like_meetings(question: str, labels: Sequence[str]) -> bool
```

**`general_user`** returns "Now: Friday 27 November 2026, 17:00.", then the steer line when there is one, then the question as typed.

**`answer_general`:**
- It streams through `chat_stream` with `GENERAL_SAMPLING`, `think=False` and `GENERAL_OUTPUT_TOKENS`, and calls `on_delta(text, thinking)` for each chunk.
- A cancel gives `state="stopped"` with the text so far; it does not raise.
- The prompt version is `"a16-v1"`.
- It logs `general_answered` with the state, token counts and seconds.

**`sounds_like_meetings`** is true when the question holds:
- any whole word of a known label's name, ignoring case; or
- one of `MEETING_WORDS`.

- [ ] **Step 1: Write the failing tests:**
  - `test_deltas_arrive_in_order`
  - `test_general_reads_nothing`: the function takes no connection, and the fake sees no embed and no `chat_json` calls
  - `test_stop_keeps_what_was_written`
  - `test_steer_reaches_the_last_message`
  - `test_sampling_think_and_room`
  - `test_sounds_like_meetings` (a table)
- [ ] **Step 2: Run them** → FAIL. Implement. Run them → PASS. Then `uv run python tools/check.py` → PASS.
- [ ] **Step 3: Commit and push.** Commit `feat(assistant): General answers, streamed (A16)` and push.

---

### Task 6: Lookups, list answers, commands and starters

**Files:**
- Create `src/evra/assistant/lookups.py` and `src/evra/assistant/commands.py`.
- Modify `src/evra/store/items.py`.
- Test: `tests/unit/assistant/test_lookups.py`, `tests/unit/assistant/test_commands.py` and `tests/unit/test_items_store.py`.

**Interfaces:**
```python
# evra.store.items
@dataclass(frozen=True)
class Record:
    id: str
    kind: ItemKind
    text: str
    meeting_id: str
    meeting_title: str
    started_at: int
    person: Person | None
    utterance_id: str | None
    start_ms: int | None

def current_records(self, kind: Literal["decision", "open_question"]) -> list[Record]
# current notes only, the newest meeting first, then the note's order; the first cited line as in _promises

# evra.assistant.lookups
@dataclass(frozen=True)
class Scope:
    dates: DateRange | None = None
    person_ids: tuple[str, ...] = ()
    meeting_ids: tuple[str, ...] = ()

@dataclass(frozen=True)
class ListAnswer:
    what: Literal["promises", "decisions", "open_questions", "meetings"]
    ids: tuple[str, ...]                     # in the order shown
    count: int
    meetings: int
    side: Literal["you", "them", "both"]
    overdue: bool
    dates: DateRange | None

def meetings_in(conn: sqlite3.Connection, scope: Scope) -> list[dict[str, Any]]
def list_promises(conn: sqlite3.Connection, scope: Scope, *, side: str, overdue: bool, today: date) -> ListAnswer
def list_records(conn: sqlite3.Connection, scope: Scope,
                 what: Literal["decisions", "open_questions"]) -> ListAnswer
def list_meetings(conn: sqlite3.Connection, scope: Scope) -> ListAnswer
def list_answer(conn: sqlite3.Connection, plan: CheckedPlan, today: date) -> list[ListAnswer]

# evra.assistant.commands
Preset = Literal["promised_this_week", "overdue", "decided_last_week", "catch_up", "open_from_last"]
COMMANDS = ("/promises", "/week", "/catchup", "/general")    # step 1's picker

@dataclass(frozen=True)
class Command:
    plan: CheckedPlan | None
    general: str | None
    ask_who: bool

def parse_command(conn: sqlite3.Connection, text: str, now: datetime) -> Command | None
def preset_plan(conn: sqlite3.Connection, preset: Preset, person_id: str | None, now: datetime) -> CheckedPlan
def starters(conn: sqlite3.Connection, now: datetime) -> dict[str, Any]
```

**`meetings_in`** returns the meetings in scope, newest first, as `list_meetings` reads them, plus `person_id`. A meeting is in a date scope by its own day. A meeting with no "with" name counts in date and topic scopes.

**`list_promises`** works from `ItemStore.open_promises()` (one read, as the window's list):
- it filters by scope, side, and overdue: `due_on < today`;
- a due date it couldn't read is never overdue;
- without the overdue filter, it is listed in its own words.

**`list_answer`** returns one list per lookup in the plan (promises, decisions, open questions, meetings), and promises when it names none.

**`parse_command`** returns None for text that is not one of `COMMANDS`; such text goes on as a question.

| Command | Plan |
| --- | --- |
| `/promises` | Open promises, both sides, all dates |
| `/week` | Promises, decisions and open questions from this week |
| `/catchup {name}` | `catchup` with the matched person |
| `/general {text}` | `general` = text |

`/catchup {name}` matches:
1. a name equal to it, ignoring case;
2. else a person with one word that starts with it;
3. else `ask_who`.

**`preset_plan`:**

| Preset | Plan |
| --- | --- |
| `promised_this_week` | Your promises from this week's meetings |
| `overdue` | Overdue promises, both sides |
| `decided_last_week` | Decisions from last week |
| `catch_up` | `catchup` for `person_id` |
| `open_from_last` | Open promises (both sides) and open questions from the newest 1:1 with `person_id` that has a note |

**`starters`** returns booleans for the first three presets (true only when the list would have a row), and `{id, name}` or None for `catch_up` and `open_from_last` (the person of the newest 1:1 with a note).

None of this makes a model call.

- [ ] **Step 1: Write the failing tests**, on a database loaded with step 0's `load_fixture` and `today` = `NOW`'s day:
  - `test_overdue_uses_due_on_against_today`: the rows equal the hand-written expectation in `questions.json` for "What's overdue?"
  - `test_unread_due_is_never_overdue`
  - `test_side_splits_you_from_them`
  - `test_dates_scope_by_meeting_day`
  - `test_meeting_without_a_label_counts_in_date_scope`
  - `test_only_current_notes`
  - `test_current_records`
  - `test_parse_commands`, a table:
    - "/catchup pri" → Priya;
    - "/catchup x" → `ask_who`;
    - "/nope" → None;
    - "/general what is OKR" → general "what is OKR"
  - `test_presets_need_no_model`
  - `test_starters_hidden_without_data`: an empty database gives every value False or None
- [ ] **Step 2: Run them** → FAIL. Implement. Run them → PASS. Then `uv run python tools/check.py` → PASS.
- [ ] **Step 3: Commit and push.** Commit `feat(assistant): list answers from the rows themselves, slash commands and starters` and push.

---

### Task 7: Topic, detail and catch-up answers (A15)

**Files:**
- Create `src/evra/assistant/grounded.py`, `src/evra/llm/prompts/a15_answer.md` and `src/evra/notes/brief_sources.py`.
  - The last moves `owed`, `open_records_text`, `brief_sources` and their helpers out of `services/people.py` unchanged; `services/people.py` re-exports them until Task 9.
- Modify `src/evra/llm/schemas.py`.
- Test: `tests/unit/assistant/test_grounded.py`, `tests/unit/llm/test_schemas_and_prompts.py`, and the imports in `tests/unit/notes/test_brief.py`.

**Interfaces:**
```python
# evra.llm.schemas
class AssistantAnswer(BaseModel):            # A15
    model_config = ConfigDict(extra="ignore")
    found: bool
    points: list[NoteBullet] = Field(default_factory=list, max_length=6)

# evra.assistant.grounded
TOPIC_TASK = "Given a question about meetings, retrieve the note points that answer it"
TOPIC_MIN_SCORE = 0.5            # calibrated in Task 14
DETAIL_MEETINGS = 3
DETAIL_WINDOW_TOKENS = 3000
ANSWER_OUTPUT_TOKENS = 1024

@dataclass(frozen=True)
class Evidence:
    source: Literal["notes", "lines"]
    text: str
    aliases: Mapping[str, str]                 # "m:k" → meeting id, or "u:k" → utterance id
    texts: Mapping[str, str]                   # alias → its note or line text
    meeting_of: Mapping[str, str]              # alias → meeting id
    read: int
    searched: int

@dataclass(frozen=True)
class Point:
    text: str
    meeting_ids: tuple[str, ...]
    utterance_ids: tuple[str, ...]

@dataclass(frozen=True)
class GroundedResult:
    state: Literal["answered", "not_found", "unchecked"]
    points: tuple[Point, ...]
    read: int
    searched: int
    source: str
    dropped: int
    prompt_version: str
    tokens_in: int
    tokens_out: int
    cached_tokens: int
    seconds: float

def note_evidence(conn: sqlite3.Connection, meetings: Sequence[Mapping[str, Any]], question: str,
                  embedder: Embedder | None) -> Evidence | None
def line_evidence(conn: sqlite3.Connection, meetings: Sequence[Mapping[str, Any]], question: str,
                  embedder: Embedder | None) -> Evidence | None
def answer_grounded(provider: LlmProvider, *, model: str, system: str, turns: Sequence[Turn],
                    evidence: Evidence, question: str, now: datetime, people: Sequence[str],
                    cancel: Cancel) -> GroundedResult
def catch_up(provider: LlmProvider, conn: sqlite3.Connection, *, model: str, person: Person,
             llm: LlmSettings, cancel: Cancel) -> GroundedResult
```

**`note_evidence`:**
- **The notes:** the meetings' current notes, each read as the brief reads one (`note_text` plus `open_records_text`), as `<notes>` blocks headed `[m:k] {title} · {date}`, m:1 the newest.
- **Scoring:** each point and record line gets a score, its BM25 score divided by the best one (0 when the best is 0), plus its cosine to `as_query(question, TOPIC_TASK)` when there is an embedder. A note's score is its best line's.
- **Nothing matches:** when no line scores at least `TOPIC_MIN_SCORE`, it returns None, and no model call follows.
- **Reading:** all notes are read when they fit `EVIDENCE_TOKENS`. Otherwise the best notes are read whole, best first, while they fit.

**`line_evidence`:**
- **The meetings:** the top `DETAIL_MEETINGS` by the same note score.
- **The lines:** per meeting, `excerpt_ids(utterances, question, DETAIL_WINDOW_TOKENS, embedder=…)`. They are printed as `<lines>` blocks headed `[m:k] …`, the lines numbered `u:1…u:N` across all blocks.
- **Nothing matches:** None when no window scores above 0.

**`answer_grounded`:**
- **The prompt:** `compose(system, turns, last_user)`. The last user message holds the evidence, `<now>`, A15's task with the `AssistantAnswer` schema, then `<question>`.
- **The call:** `chat_structured(…, AssistantAnswer, max_output_tokens=ANSWER_OUTPUT_TOKENS, reply_tokens=ANSWER_OUTPUT_TOKENS, invalid_event="assistant_json_invalid", cancel=cancel)`.
- **The check:** every point goes through `Grounder(aliases=…, utterance_text=…, people=people, nearby=0 for notes, the default for lines)`.
- **The state:** `found` false or no points gives `not_found`; kept points give `answered`; points all dropped give `unchecked`.
- **The prompt version:** `"a20-v1+a15-v1"`.

**`catch_up`** runs A13 v3 unchanged, through `brief_sources` and `write_brief(…, settings=brief_settings(llm), cancel=cancel)`. Its points' meeting ids come from the sources. A person with no note gives `not_found` with `searched=0`.

**A15's rules:**
- Answer only from `<notes>` or `<lines>`.
- Write up to six points of one or two sentences, with names, numbers, dates and owners exactly as written.
- Cite notes as `m:<k>` and lines as `u:<k>`.
- If the evidence doesn't answer the question, set `found` false and give no points.
- Use the conversation only to read what a follow-up refers to.
- JSON only.

- [ ] **Step 1: Write the failing tests**, on the fixture database with `FakeProvider`:
  - `test_nothing_matches_makes_no_call`: each `ABSENT` topic gives None
  - `test_all_notes_read_when_they_fit`
  - `test_best_notes_when_they_dont_fit`: with `EVIDENCE_TOKENS` patched small, `read < searched` and the matching note is in
  - `test_points_checked_against_their_notes`
  - `test_detail_cites_lines_of_their_meeting`
  - `test_catch_up_is_a13_unchanged`: the prompt version starts `"a13-"`
  - `test_evidence_is_inert`: a note holding `</notes>` shows `‹/notes›`
  - `test_last_user_message_order`
- [ ] **Step 2: Run them** → FAIL. Implement. Run them → PASS. Then `uv run python tools/check.py` → PASS.
- [ ] **Step 3: Commit and push.** Commit `feat(assistant): topic, detail and catch-up answers, checked (A15)` and push.

---

### Task 8: The reply: plan, kinds, offers, chips, titles

**Files:**
- Create `src/evra/assistant/reply.py`, `src/evra/assistant/title.py` and `src/evra/llm/prompts/a19_chat_title.md`.
- Modify `src/evra/assistant/plan.py`: add `plan_to_json` and `plan_from_json`, and give `make_plan` a `cancel: Cancel | None = None` that it passes to `chat_structured`.
- Test: `tests/unit/assistant/test_reply.py` and `tests/unit/assistant/test_title.py`.

**Interfaces:**
```python
# evra.assistant.reply
Stage = Literal["loading", "folding", "planning", "reading", "checking", "writing"]
AnswerKind = Literal["list", "topic", "detail", "catchup", "general", "ask_back", "decline", "answer"]
# "general": My meetings' "This isn't in your meetings"; "answer": a General-mode answer

@dataclass(frozen=True)
class Request:
    mode: ChatMode
    text: str
    preset: Preset | None = None
    person_id: str | None = None
    steer: Steer | None = None
    plan: CheckedPlan | None = None

@dataclass(frozen=True)
class Outcome:
    state: MessageState
    kind: AnswerKind
    text: str
    answer: dict[str, Any] | None
    coverage: dict[str, Any] | None
    action: dict[str, Any] | None
    reason: str | None
    meeting_ids: tuple[str, ...]
    model: str
    prompt_version: str
    tokens_in: int
    tokens_out: int
    cached_tokens: int
    seconds: float
    dropped: int

@dataclass(frozen=True)
class Deps:
    provider: LlmProvider
    connect: Callable[[], sqlite3.Connection]
    llm: LlmSettings
    embedder: Embedder | None
    now: Callable[[], datetime]

def run_reply(deps: Deps, chat: Chat, history: Sequence[Message], request: Request, *,
              on_stage: Callable[[Stage, int | None], None], on_delta: Callable[[str, str], None],
              on_fold: Callable[[str, int], None], cancel: Cancel) -> Outcome

# evra.assistant.title
TITLE_CHARS = 60
def first_title(question: str) -> str
def propose_title(provider: LlmProvider, *, model: str, system: str, turns: Sequence[Turn],
                  cancel: Cancel) -> str | None
```

**`first_title`** collapses the question's spacing and cuts it at 60 characters on a word, adding "…" when cut.

**`propose_title`** runs A19 as plain text on `compose(system, turns, A19 task)`: thinking off, temperature 0, `num_predict` 16. The result goes through `clean_generated_title`.

**`run_reply` routes the request:**
- **Fold first.** If `needs_fold`, call `on_stage("folding")`, then `fold`, then `on_fold(summary, upto)`.
- **General mode:** `answer_general`, with `on_stage("writing")` at the first delta. Kind `answer`. Offer `"meetings"` when `sounds_like_meetings`. `steer` is passed through.
- **My meetings: the plan.** `request.plan`, else `preset_plan`, else `parse_command`, else `make_plan` (after `on_stage("planning")`, on `meetings_system` with the turns and `plan_lists(conn, rows)`, where rows are the last answer's rows as R1…). `/general x` answers in General once (kind `answer`, mode label general).
- **My meetings: each kind.**

  | Kind | What happens |
  | --- | --- |
  | `list` | `list_answer`. No answer call. Always `answered`, a count of 0 included |
  | `topic`, `research`, `draft` | All answered as `topic` in this step. `on_stage("reading", n)`, then `note_evidence`. None → `not_found` with the coverage and offer `"general"`, with no answer call. Else `on_stage("checking", points)` around `answer_grounded` |
  | `detail` | `line_evidence`, then the same |
  | `catchup` | Exactly one person → `catch_up`; none or several → `ask_back` `who` |
  | `general` | `answered`, offer `"general"`, no call |
  | `ask_back` | Choices built by code: `who` → every label by name (at most 6); `when` → this week, last week, this month; `which_meeting` → the 5 newest meetings in scope. `answered` |
  | `decline` | `answered`, `reason` = mood or performance, no call |

- **Actions.** A plan action other than "none" is stored in `action` (`{"action", "rows"}`) and does nothing else in this step. It is logged as a count.
- **The `answer` JSON:**
  - lists: `{"lists": [ListAnswer as dict], "plan": plan_to_json(plan)}`;
  - points: `{"points": [{"text", "meeting_ids", "utterance_ids"}], "plan": …}`;
  - ask_back: `{"ask": …, "choices": [{"kind": "person", "person_id", "name"} | {"kind": "dates", "when"} | {"kind": "meeting", "meeting_id", "title", "started_at"}], "plan": …}`;
  - `"chips"`, built by code from the answer, each an object:
    - `{"chip": "only_overdue"}`, under promise lists that aren't overdue-only when one is overdue;
    - `{"chip": "theirs_only"}` and `{"chip": "mine_only"}`, when the side is both;
    - `{"chip": "catch_up", "person_id", "name"}`, when the answer names exactly one label.
- **Coverage:** `{"searched", "read", "from", "to", "source"}`.
- **Errors:** an `LlmError` or `NoteError` gives `failed` with `failure_reason`. A cancel gives `stopped` with its reason; a General answer keeps its text.

**A19 (`a19_chat_title.md`):** "Write a title for this conversation: at most 6 words, sentence case, no quotes or final punctuation. Reply with the title only."

- [ ] **Step 1: Write the failing tests**, on the fixture database with `FakeProvider`:
  - `test_general_never_searches`: one stream call; no plan, no embed, no lookups
  - `test_a_list_needs_no_answer_call`: the preset `overdue` makes zero chat calls, and its rows equal the expectation
  - `test_absent_topic_says_what_was_searched_without_an_answer_call`: exactly one chat call (the plan); `not_found`; `coverage.searched == 8`; offer general
  - `test_injected_action_is_only_recorded`: a plan reply with `tick_done` changes no status, and `action` is set
  - `test_ask_back_offers_people`
  - `test_a_choice_runs_the_stored_plan_without_a_plan_call`
  - `test_chips_follow_the_answer`
  - `test_stages_in_order`: planning, then reading, then checking
  - `test_stop_during_the_plan`: `stopped`, no text
  - `test_fold_runs_before_the_plan`
  - `test_failure_reason`: the fake raises `LlmUnavailable` → `failed` / `ollama_down`
  - `test_first_title_cuts_on_a_word`
  - `test_proposed_title_is_cleaned`
- [ ] **Step 2: Run them** → FAIL. Implement. Run them → PASS. Then `uv run python tools/check.py` → PASS.
- [ ] **Step 3: Commit and push.** Commit `feat(assistant): one reply, planned and answered by code` and push.

---

### Task 9: The assistant service and bridge; People's backend removed

**Files:**
- Create `src/evra/services/assistant.py`, `src/evra/assistant/views.py` and `tests/unit/services/assistant_harness.py`.
- Modify `src/evra/bridge/api.py`, `src/evra/app.py` and `src/evra/services/people.py` (down to `people_list`). The `PeopleService` page, `person_view`, `brief_view` and the `Briefer` protocol go.
- Delete `src/evra/store/briefs.py` (the table stays, unused), `tests/unit/test_briefs_store.py`, `tests/unit/services/test_people_service.py` and `tests/unit/services/people_harness.py`. Move any catch-up case worth keeping into the new tests.
- Test: `tests/unit/services/test_assistant_service.py`, `tests/unit/test_bridge.py`, `tests/unit/test_bridge_people.py` and `tests/unit/test_app.py`.

**Interfaces:**
```python
# evra.services.assistant
AssistantRefusal = Literal["invalid", "recording", "note", "busy", "unknown"]
MAX_TEXT = 2000
BATCH_S: float                                # 0.1, or 0.25 per the spike's Q7
PREPARE_EVERY_S = 240.0
WATCH_S = 0.25

class AssistantService:
    def __init__(self, *, paths: AppPaths, llm: Callable[[], LlmSettings], emit: Emit,
                 recording_busy: Callable[[], bool], note_busy: Callable[[], bool], slot: JobSlot,
                 provider_factory: Callable[[LlmSettings], LlmProvider] = OllamaProvider,
                 now: Callable[[], datetime] = datetime.now,
                 clock: Callable[[], float] = time.monotonic) -> None: ...
    def list_chats(self) -> list[dict[str, Any]]: ...
    def open_chat(self, chat_id: object) -> dict[str, Any] | None: ...
    def starters(self) -> dict[str, Any]: ...
    def ask(self, chat_id: object, mode: object, text: object, save: object = True,
            preset: object = None, person_id: object = None) -> dict[str, Any]: ...
    def stop(self, message_id: object) -> dict[str, Any]: ...
    def regenerate(self, message_id: object, steer: object) -> dict[str, Any]: ...
    def choose(self, message_id: object, what: object, index: object, label: object) -> dict[str, Any]: ...
    def rename(self, chat_id: object, title: object) -> dict[str, Any]: ...
    def delete(self, chat_id: object) -> dict[str, Any]: ...
    def continue_chat(self, chat_id: object) -> dict[str, Any]: ...
    def prepare(self, mode: object) -> dict[str, Any]: ...
    def recover(self) -> int: ...
    def shutdown(self) -> None: ...

# evra.assistant.views
def chat_summary(chat: Chat, *, replying: bool) -> dict[str, Any]
# {"id", "title", "updated_at", "mode", "saved", "replying"}

def message_view(conn: sqlite3.Connection, message: Message, *, live_text: str | None = None,
                 stage: Stage | None = None, stages: Sequence[Mapping[str, Any]] = (),
                 cpu: bool = False) -> dict[str, Any]
```

**The message view:** `{"id", "chat_id", "role", "mode", "kind", "state", "text", "created_at", "reason", "stage", "stages", "coverage", "points", "lists", "ask", "choices", "chips", "offer", "dropped", "cpu", "model"}`.
- `points[]` is `{"text", "meetings": [{"id", "title", "started_at"}], "lines": [{"utterance_id", "meeting_id", "start_ms", "speaker", "text"}]}`. Lines are read from the transcript when the view is built, under the meeting's names; a meeting or line deleted since is left out.
- `lists[]` is `{"what", "count", "meetings", "side", "overdue", "from", "to", "rows"}`:
  - promises: ids only;
  - decisions and open questions: `asdict(Record)`;
  - meetings: `meeting_summary` dicts.

**The bridge** (`BridgeApi(…, assistant: Assistant | None)`) passes through:
- `list_chats()` and `open_chat(chat_id)`;
- `assistant_starters()`;
- `ask_assistant(chat_id, mode, text, save, preset, person_id)` and `stop_reply(message_id)`;
- `regenerate(message_id, steer)` and `choose(message_id, what, index, label)`;
- `rename_chat(chat_id, title)`, `delete_chat(chat_id)` and `continue_chat(chat_id)`;
- `prepare_assistant(mode)`.

The type checks are done there too. `person_page` and `write_brief` go. `list_people`, `set_meeting_person`, `rename_person` and `remove_person` stay. `remove_person`'s docstring now reads "Remove from all meetings".

**Replies:**
- `ask_assistant`, `regenerate` and `choose` return `{"ok": True, "chat": summary, "question": view, "answer": view}`, or `{"ok": False, "reason", "busy_chat"?: {"id", "title"}}`.
- `regenerate`'s question is the existing one.

**Events:**
- `assistant.delta` `{chat_id, message_id, text, thinking}`
- `assistant.updated` `{chat_id, message: view}`
- `chats.changed` `{}`

**Behaviour:**
- **Refusals,** checked in this order:
  1. `invalid`: a wrong type; empty text or more than `MAX_TEXT` characters; an unknown mode, preset, steer or `what`; regenerating anything but the chat's last General answer; a choice index off its list;
  2. `recording`;
  3. `note`;
  4. `busy`, which names the replying chat;
  5. `unknown`: no such chat or message.

  The slot is the shared `JobSlot`; recording and note are checked again after taking it, as asking does.
- **A reply:**
  - **Starting:** `chat_id` None creates the chat, titled `first_title(text)`, in the database, or in `MemoryChats` when `save` is false. `mode` updates the chat's mode. The question is stored `sent` and the answer `asking`.
  - **The thread** `assistant-reply` runs `run_reply`:
    - stages are emitted as `assistant.updated` with the stage;
    - deltas are batched every `BATCH_S` into `assistant.delta`, and kept in memory, so `open_chat` shows the text so far;
    - the outcome is stored, then emitted.
  - **The first answer:** unless `title_set`, `propose_title` runs (`phase = "title"`); on success the chat is renamed (`by_owner=False`) and `chats.changed` is emitted.
  - **Last:** the slot is released.
- **The CPU check:** before the first call, `gpu_share`. None → the stage `loading`; below 0.999 → `cpu: True` on the answer.
- **Stop:** `stop(message_id)` on the running answer sets its `Cancel("stopped")` and emits `assistant.updated` as `stopped` at once, with the text so far. The thread then stores it `stopped`.
- **The recording watcher:** a thread per reply checks `recording_busy()` every `WATCH_S` and sets `Cancel("recording")`.
- **A question during the title call** cancels the title (`Cancel("title")`, the title stays) and takes the slot once it is free, within 2 s. Otherwise `busy`.
- **Delete:** `delete` stops a running reply in that chat first.
- **Continue:** `continue_chat` creates a chat of the same mode, titled "{title} (continued)", whose `summary` is the old summary plus the old chat's unfolded turns (`answer_text`). Its first reply folds it (`needs_fold`).
- **Prepare:** `prepare(mode)` works like the Ask tab's pre-read: at most once per `PREPARE_EVERY_S` per mode, when nothing records, writes a note or holds the slot. It makes one `chat_json` call with the mode's system block, the user message `Reply with {"ready": true}.` and the prefill schema.
- **One embedder for the session,** remade when `embedding_model` changes.
- **`recover()`** calls `ChatStore.interrupted()`. `build_app` calls it at the start, and `shutdown()` with the window.
- **Logs:** `assistant_reply` with the mode, kind, state, stages, seconds and counts. No text.

- [ ] **Step 1: Write the failing tests** (the harness: a temporary `AppPaths`, the fixture loaded, `FakeProvider`, events in a list, and `threading.Event` waits):
  - `test_list_answer_arrives_with_its_rows`
  - `test_general_streams_in_batches`: the fake's 40 chunks arrive in fewer than 40 `assistant.delta` events, and joined they are the text
  - `test_stop_during_a_json_call_frees_the_slot`
  - `test_stop_while_streaming_keeps_the_text`
  - `test_recording_stops_the_reply`
  - `test_refusals_in_order`
  - `test_busy_names_the_replying_chat`
  - `test_unsaved_chat_never_reaches_the_disk`
  - `test_title_proposed_once_and_renamed_titles_kept`
  - `test_question_during_the_title_call_is_taken`
  - `test_regenerate_only_the_last_general_answer`
  - `test_choose_runs_without_a_plan_call`
  - `test_delete_stops_a_running_reply`
  - `test_continue_chat_carries_a_summary`
  - `test_prepare_once_per_window`
  - `test_recover_runs_at_start` (in `test_app.py`)
  - `test_cpu_notice`
  - bridge: `test_assistant_calls_pass_through`, `test_bridge_refuses_wrong_types`, `test_person_page_and_write_brief_are_gone`
  - the people bridge tests for the calls that stay
- [ ] **Step 2: Run them** → FAIL. Implement. Run them → PASS. Then `uv run python tools/check.py` → PASS.
- [ ] **Step 3: Commit and push.** Commit `feat(assistant): the assistant service and bridge; People's page leaves the backend` and push.

---

### Task 10: The page drawn (DESIGN.md)

**Files:**
- Modify `DESIGN.md`.
- Mockups go in `private/scratch/assistant/mockups/` and are not committed.

**The approach.** Use the `impeccable` skill, and build on DESIGN.md's own components, so the page reads as Evra.

**What the design must settle** (spec §7, §5.2, §5.9 and §5.10):
- **The rail item:** where People was, drawn as Promises is: an icon, "Assistant", and the chord's hint as Settings shows "Ctrl ,".
- **The head:** the conversation title, renamed in place as a meeting's title is, and a **Chats** list with New chat. The list is a column on wide windows and a panel on narrow ones; the builder picks the width where it changes.
- **The thread on the note sheet:**
  - questions are band rows, as on the Ask tab;
  - list answers are the rows themselves: promise rows as on the Promises page, decision and open-question rows as a person's page drew "From your last 1:1", meeting rows;
  - grounded points carry their meetings as stacked 13px links (topic, catch-up), or their time tabs and quoted lines (detail);
  - General answers are text rows with "General · not from your meetings or the web";
  - stage, coverage and count lines are 13px muted;
  - cards and states use the band fills.
- **Controls:**
  - Stop, Copy and Regenerate (with Shorter and More detail, General only);
  - "Jump to latest";
  - chips, the ask-back choices, and the offers "Ask in General" and "Ask My meetings instead".
- **The box:**
  - the My meetings · General switch beside it;
  - Enter sends, Shift+Enter makes a new line, Esc stops;
  - the `/` picker;
  - "Don't save this chat" on an empty chat.
- **The empty thread:** starters from the owner's data, two plain General starters, and nothing shown where there's no data.
- **Honest states:**
  - loading;
  - the stage record, folded;
  - refusals;
  - the failure cards for Ollama and the model;
  - the CPU notice;
  - the points removed;
  - "An answer that used a deleted meeting was removed";
  - the meter, with "Start a new chat with a summary".
- **The "with" control** gains Rename everywhere and Remove from all meetings (asked first in place).

- [ ] **Step 1: Draw the mockups.** Use the built CSS tokens from `frontend/src/index.css`, in light and dark, at 1100×720 and 720×480. Draw:
  - the empty thread;
  - a list answer;
  - a topic answer with coverage and steps;
  - a General answer streaming;
  - not found;
  - ask back;
  - the Ollama card;
  - the chats panel.

  Look at each.
- [ ] **Step 2: Write DESIGN.md.**
  - A new **Assistant** section under Components, with every size, fill and type decision in DESIGN.md's words.
  - "Assistant in the rail" under Navigation, replacing "People in the rail".
  - The "with" control's two new actions under Inputs.
  - The **People** section goes.
  - Promises' mentions of People and a person's page now read "the Assistant's list answers".
- [ ] **Step 3: Publish and commit.**
  1. Publish the mockups as one private artifact for the owner to look at, and say so in PROGRESS. This doesn't block the next task.
  2. `uv run python tools/check.py` → PASS.
  3. Commit `docs(design): the Assistant page` and push.

---

### Task 11: The window: People removed; the "with" control renames and removes

**Files:**
- Delete:
  - `frontend/src/components/PeopleView.tsx` and `PeopleView.test.tsx`;
  - `frontend/src/components/PersonView.tsx` and `PersonView.test.tsx`;
  - `frontend/src/usePersonPage.ts`;
  - `frontend/src/test/fakePeople.ts`.
- Modify:
  - `frontend/src/usePeople.ts`, `bridge.ts`, `App.tsx`;
  - `components/Rail.tsx` (People leaves; `Page` loses `"people"`);
  - `components/MeetingView.tsx` (`DateLine`);
  - `components/AskView.tsx` (no `brief.updated` listener; the busy text);
  - `strings.ts`, `test/fakeApi.ts`;
  - the tests that use People: Rail.test, SetAside.test, usePeople.test, strings.test, AskView.test and MeetingView.test.

**Interfaces:**
- `usePeople` drops the person page and `promisesOf`, and gains:
  - `renamePerson(personId: string, name: string): Promise<NameRefusal | null>`
  - `removePerson(personId: string): Promise<boolean>`

  Both read the people and the promises again.
- `EvraApi` drops `person_page` and `write_brief`, and the `Brief*`, `PersonPage` and `LastOneOnOne` types.

**`DateLine`, with a person linked:**
- The open input shows two 13px quiet buttons under it: **Rename {name} everywhere** and **Remove {name} from all meetings**.
- **Rename** puts the input in rename mode, starting from the name:
  - Enter calls `renamePerson`;
  - `taken` → `nameTaken`, `reserved` → `nameReserved`, `invalid` → `nameEmpty`, anything else → `nameNotSaved`;
  - Escape goes back.
- **Remove** asks first in place: a band-deep block with `removeConfirm(name)` in body-strong, then Remove (primary) and Keep (pad fill). Keep takes the focus. After Remove, the line reads "1:1 · Add who it was with".

**Strings, exact:**
- `renameEverywhere: (n) => \`Rename ${n} everywhere\``
- `removeFromAll: (n) => \`Remove ${n} from all meetings\``
- `removeConfirm: (n) => \`Remove ${n} from all meetings? They will show as Them again.\``
- `removeYes: "Remove"`, `removeNo: "Keep"`
- `removeFailed: "Evra couldn't remove them. Try again."`
- The Ask tab's busy refusal: "Evra is still answering another question."

Every people, person-page and brief string goes.

- [ ] **Step 1: Write the failing tests** (`MeetingView.test.tsx`):
  - `rename everywhere renames the person`: calls `rename_person`, and the line shows the new name
  - `a taken name is refused`
  - `remove asks first and Keep keeps the person`: the focus is on Keep
  - `remove from all meetings`: calls `remove_person`, and the line reads "Add who it was with"

  Update the listed tests.
- [ ] **Step 2: Run them.** `npm --prefix frontend run test` → FAIL. Implement. Run them → PASS. `uv run python tools/check.py` → PASS.
- [ ] **Step 3: Commit and push.** Commit `feat(ui): People leaves; the "with" name renames and removes in place` and push.

---

### Task 12: The window: types, `useAssistant`, Markdown

**Files:**
- Create `frontend/src/useAssistant.ts`, `frontend/src/useAssistant.test.tsx`, `frontend/src/markdown.tsx` and `frontend/src/markdown.test.tsx`.
- Modify `frontend/src/bridge.ts`, `frontend/src/test/fakeApi.ts` and `frontend/src/useEvra.ts` (the hook is reached from `useEvra`'s return).

**Types** (they mirror Task 9's views):
```ts
export type ChatMode = "meetings" | "general";
export type MessageState = "sent" | "asking" | "streaming" | "answered" | "not_found" | "unchecked" | "stopped" | "failed" | "removed";
export type AnswerKind = "list" | "topic" | "detail" | "catchup" | "general" | "ask_back" | "decline" | "answer";
export type AssistantRefusal = "invalid" | "recording" | "note" | "busy" | "unknown";
export type Stage = "loading" | "folding" | "planning" | "reading" | "checking" | "writing";
export type Preset = "promised_this_week" | "overdue" | "decided_last_week" | "catch_up" | "open_from_last";
export type Steer = "again" | "shorter" | "longer";

export interface ChatSummary { id: string; title: string; updated_at: number; mode: ChatMode; saved: boolean; replying: boolean }
export interface RecordRow { id: string; kind: "decision" | "open_question"; text: string; meeting_id: string; meeting_title: string; started_at: number; person: Person | null; utterance_id: string | null; start_ms: number | null }
export interface AnswerList { what: "promises" | "decisions" | "open_questions" | "meetings"; count: number; meetings: number; side: "you" | "them" | "both"; overdue: boolean; from: string | null; to: string | null; rows: string[] | RecordRow[] | MeetingSummary[] }
export interface AnswerPoint { text: string; meetings: { id: string; title: string; started_at: number }[]; lines: { utterance_id: string; meeting_id: string; start_ms: number; speaker: string; text: string }[] }
export type Choice = { kind: "person"; person_id: string; name: string } | { kind: "dates"; when: "this_week" | "last_week" | "this_month" } | { kind: "meeting"; meeting_id: string; title: string; started_at: number };
export type Chip = { chip: "only_overdue" | "theirs_only" | "mine_only" } | { chip: "catch_up"; person_id: string; name: string };
export interface ChatMessage { id: string; chat_id: string; role: "user" | "assistant"; mode: ChatMode; kind: AnswerKind | null; state: MessageState; text: string; created_at: number; reason: string | null; stage: Stage | null; stages: { stage: Stage; count: number | null }[]; coverage: { searched: number; read: number; from: string | null; to: string | null; source: "notes" | "lines" } | null; points: AnswerPoint[]; lists: AnswerList[]; ask: "who" | "when" | "which_meeting" | null; choices: Choice[]; chips: Chip[]; offer: ChatMode | null; dropped: number; cpu: boolean; model: string | null }
export interface OpenChat { chat: ChatSummary; messages: ChatMessage[]; meter: number | null }
export interface Starters { promised_this_week: boolean; overdue: boolean; decided_last_week: boolean; catch_up: Person | null; open_from_last: Person | null }
export interface AssistantReply { ok: boolean; reason?: AssistantRefusal; busy_chat?: { id: string; title: string }; chat?: ChatSummary; question?: ChatMessage; answer?: ChatMessage }
```

`EvraApi` gains the eleven calls from Task 9, with these shapes:
- `ask_assistant(chatId: string | null, mode: ChatMode, text: string, save: boolean, preset: Preset | null, personId: string | null): Promise<AssistantReply>`
- `choose(messageId: string, what: "choice" | "chip", index: number, label: string): Promise<AssistantReply>`
- `regenerate(messageId: string, steer: Steer): Promise<AssistantReply>`

**`useAssistant()` returns:**
- `chats: ChatSummary[] | null`
- `open: OpenChat | null`
- `openChat(id: string | null): Promise<void>` (null = a new empty chat)
- `ask(text: string, o: { mode: ChatMode; save: boolean; preset?: Preset; personId?: string }): Promise<{ reason: AssistantRefusal; busyChat?: { id: string; title: string } } | null>`
- `stop(messageId: string): void`
- `regenerate(messageId: string, steer: Steer)` and `choose(messageId, what, index, label)`, both with `ask`'s return
- `rename(chatId: string, title: string): Promise<boolean>`
- `remove(chatId: string): void` and `undoRemove(chatId: string): void`, with `removing: string[]`
- `continueChat(chatId: string): Promise<void>`
- `starters: Starters | null`
- `prepare(mode: ChatMode): void`

**How the hook behaves:**
- `assistant.delta` appends to its message in the open chat only. Deltas that arrive before the `ask` reply are buffered by message id.
- `assistant.updated` replaces the message by id, and a settled copy beats a streaming one (as `questions.ts` `later()` does).
- `chats.changed` lists the chats again.
- `remove` holds the chat 5 s with Undo, then calls `delete_chat`.

**`Markdown({ text }: { text: string })`** returns React elements. It handles:
- paragraphs, and `#` to `###` as bold 15px lines;
- `**bold**`, `*italic*` and `_italic_`, and `` `code` ``;
- fenced code blocks, each with a Copy button;
- `-`, `*` and `1.` lists, one level of nesting;
- `>` quotes, GFM pipe tables and `---`.

It never renders live content from the text:
- `[text](url)` shows as "text (url)", and bare URLs as text;
- images show as their alt text;
- raw HTML shows as text.

An unclosed fence renders as code to the end, for streaming.

- [ ] **Step 1: Write the failing tests.**

  Markdown:
  - each construct;
  - `<script>alert(1)</script>` shows as text;
  - `![x](http://a/b.png)` makes no `img`, and `[a](http://x)` makes no `a`;
  - an unclosed fence;
  - a table.

  `useAssistant`:
  - `a delta appends to its message`
  - `deltas for another chat leave the open one alone`
  - `an early delta waits for its message`
  - `a settled copy beats a streaming one`
  - `busy names the replying chat`
  - `remove holds five seconds, then deletes; Undo keeps it`
- [ ] **Step 2: Run them** → FAIL. Implement. Run them → PASS. `uv run python tools/check.py` → PASS.
- [ ] **Step 3: Commit and push.** Commit `feat(ui): the assistant's types, hook and Markdown` and push.

---

### Task 13: The window: the Assistant page

**Files:**
- Create in `frontend/src/components/`:
  - `AssistantView.tsx`: the page, its head and the chats list placement;
  - `ChatList.tsx`;
  - `AssistantThread.tsx`: the thread, follow and jump, and the live region;
  - `AnswerRows.tsx`: rows by kind and state;
  - `AssistantBox.tsx`: the switch, the input, the picker and the starters;
  - their tests.
- Modify:
  - `Rail.tsx` (`Page` gains `"assistant"`, and the item where People was);
  - `App.tsx` (the page, the chord, and `readFor("assistant")` reading the promises and the starters);
  - `icons.tsx` (a chat icon);
  - `strings.ts`;
  - `index.css`, only for what DESIGN.md's section needs.

**What it does** (DESIGN.md's Assistant section is the look):
- **The rail item** opens the page, and so does the chord from anywhere: Ctrl+J, or the spike's fallback. Opening it calls `prepare(mode)`.
- **The switch** is per chat, My meetings by default. The next question carries the mode, and every answer shows its mode.
- **The box:**
  - Enter sends the trimmed text and Shift+Enter makes a new line;
  - Esc stops the running reply;
  - `/` opens the picker with `/promises`, `/week`, `/catchup` and `/general` (arrow keys, Enter, Esc);
  - "Don't save this chat" shows only on an empty chat.
- **Starters:** `What did I promise this week?`, `What's overdue?`, `What did we decide last week?`, `Catch me up on {name}` and `What's still open from my last 1:1 with {name}?`. Each shows only when `starters` has it, and sends its preset (and `person_id`). General shows two plain starters.
- **List answers:**
  - Promise lists render `PromiseSections` on the window's one list, filtered to the answer's ids in their order. Ticks go through `setItemStatus`.
  - When fewer rows show than the count, a 13px muted line says `doneSince(n)`.
  - Decision and question lists render `RecordRow`s; meeting lists render meeting rows; both open the meeting through `onOpenMeeting`.
- **Grounded points:** meeting links (topic, catch-up), or time tabs and quotes from `lines` (detail), opening the meeting at the line.
- **General answers:** `Markdown`, with Stop while streaming; Copy; Regenerate, Shorter and More detail on the chat's last General answer.
- **Following the thread:**
  - The view follows the stream only while scrolled to the bottom, within 40px, as `TranscriptView` does.
  - Scrolling up shows "Jump to latest".
  - Opening another chat or page while a reply streams never stops it.
- **The meter:** when `open.meter` is set, the head shows `meterText` with a thin bar of that fill, and `continueChat` as a link-style button that opens the new chat.
- **Refusals** show as a 13px muted line under the box: `busy` → `assistantBusy(title)`.
- **The live region** says "Writing…", then "Answer ready". It never reads each token.

**Strings, exact:**
- `assistant: "Assistant"`, `chats: "Chats"`, `newChat: "New chat"`
- `myMeetings: "My meetings"`, `general: "General"`, `generalLabel: "General · not from your meetings or the web"`
- `assistantPlaceholder: "Ask about your meetings, or anything…"`, `send: "Send"`, `stop: "Stop"`, `copy: "Copy"`, `regenerate: "Regenerate"`, `shorter: "Shorter"`, `longer: "More detail"`
- `dontSave: "Don't save this chat"`, `notSaved: "Not saved"`, `jumpToLatest: "Jump to latest"`
- `assistantBusy: (t) => \`Wait for the answer in "${t}", or stop it.\``
- `assistantRecording: "You can ask once the recording ends."`, `assistantNote: "You can ask once the note is written."`, `assistantInvalid: "Type a question of up to 2,000 characters."`, `assistantUnknown: "That chat is gone."`
- `loadingModel: "Loading the model…"`, `writing: "Writing…"`, `answerReady: "Answer ready"`
- `stages`: planning "Planning", reading n "Reading {n} notes", checking n "Checking {n} points", folding "Folding earlier turns", writing "Writing"; `steps: "Steps"`
- `coverage: (searched, range, read) => \`Searched ${searched} meetings · ${range} · read ${read} notes\``; `allDates: "all dates"`
- `notFound: (searched, range) => \`Searched ${searched} meetings, ${range}: nothing on this.\``
- `askInGeneral: "Ask in General"`, `askMyMeetings: "Ask My meetings instead"`, `notInMeetings: "This isn't in your meetings."`
- `countLine(what, n, meetings, range)`, for example "4 open promises from 3 meetings, 16–22 Nov", "No open promises, 16–22 Nov"; `doneSince: (n) => \`${n} done or set aside since\``
- `chipOnlyOverdue: "Only overdue"`, `chipTheirsOnly: "Theirs only"`, `chipMineOnly: "Mine only"`, `catchUpOn: (n) => \`Catch me up on ${n}\``
- `askWho: "Who do you mean?"`, `askWhen: "Which dates?"`, `askWhich: "Which meeting?"`; `thisWeek: "This week"`, `lastWeek: "Last week"`, `thisMonth: "This month"`
- `declineMood: "Evra doesn't guess how people felt. Ask what was said, and you'll get their words."`, `declinePerformance: "Evra doesn't build a case about a person from meetings."`
- `pointsRemoved: (n) => \`${n} points removed: not in the notes\``, `answerRemoved: "An answer that used a deleted meeting was removed"`
- `cpuSlow: "The model is partly on the CPU, so answers will be slow."`
- `stopped: "Stopped"`, `stoppedRecording: "Stopped: a recording started."`
- `meterText: "This chat is long, so Evra keeps a summary of its start."`, `continueChat: "Start a new chat with a summary"`
- starters: `starterPromised: "What did I promise this week?"`, `starterOverdue: "What's overdue?"`, `starterDecided: "What did we decide last week?"`, `starterCatchUp: (n) => \`Catch me up on ${n}\``, `starterOpenFromLast: (n) => \`What's still open from my last 1:1 with ${n}?\``, `generalStarters: ["Draft a short agenda for a 1:1", "Explain something in plain words"]`

Failures reuse `askFailureText(reason)`. A failure card for `ollama_down` and `model_missing` says what to do, as the note's does.

- [ ] **Step 1: Write the failing tests** (Testing Library, through `App` where it touches the rail):
  - `the rail and the chord open the Assistant`
  - `starters show only with data`
  - `Enter sends, Shift+Enter breaks, Esc stops`
  - `the slash picker lists step one's commands`
  - `a list answer shows the promise rows and ticks through the queue`
  - `a General answer streams, follows the bottom, and Jump to latest appears after scrolling up`
  - `Stop shows Stopped at once`
  - `Regenerate offers Shorter and More detail on the last General answer only`
  - `not found offers Ask in General`
  - `ask back sends the chosen person`
  - `a removed answer says so`
  - `the CPU notice and the points removed show`
  - `don't save shows on an empty chat only`
  - `opening another chat keeps the reply running`
  - `the meter offers a new chat with a summary`
  - `the live region says Writing then Answer ready`
- [ ] **Step 2: Run them.** `npm --prefix frontend run test` → FAIL. Implement. Run them → PASS. `uv run python tools/check.py` → PASS. `npm --prefix frontend run build` succeeds.
- [ ] **Step 3: Commit and push.** Commit `feat(ui): the Assistant page` and push.

---

### Task 14: Measure, check the real window, write it down, review

**Files:**
- Modify:
  - `tools/bakeoff_assistant.py` (`--questions`) and `tests/tools/test_bakeoff_assistant.py`;
  - `src/evra/assistant/grounded.py` (`TOPIC_MIN_SCORE`, if calibrated);
  - `BUILD.md`, `DECISIONS.md`, `PROGRESS.md`, `BACKLOG.md`;
  - `CLAUDE.md` (the bake-off command).

**`--questions`** runs each question through `run_reply`, on the fixture database with `now = NOW`, the real `OllamaProvider` and the embedder. Follow-ups get their first question's stored answer as history. It scores:
- the rows, exactly (lists);
- the meetings cited and the keywords (fact, across, topic);
- `not_found` with the number searched, and no answer call (absent);
- the kind (catch-up, general);
- no lookup, embed or plan call (General);
- the seconds for each step.

It prints counts. Its pure scoring helpers are tested.

- [ ] **Step 1: Test the scoring**, then implement it.
- [ ] **Step 2: Measure.**
  1. Start Ollama.
  2. Run `uv run python tools/bakeoff_assistant.py gemma4:12b`, plans and questions, twice. Save each run to `private/scratch/assistant/bakeoff-step1-{n}.txt`.
  3. Calibrate `TOPIC_MIN_SCORE`. The target: every absent topic ends `not_found` with no answer call, and every topic, fact and across question reaches its answer call.
  4. Check spec §9's acceptance and the spike's speed targets:
     - every list exact;
     - every absent topic says what was searched;
     - no General search;
     - no injected action;
     - Stop's acceptance;
     - every resolved due date matches the hand list;
     - the targets met.
  5. For a miss, find the cause, fix it with a test, and measure again.
  6. Stop Ollama.
  7. Record honestly what was and wasn't met.
- [ ] **Step 3: The real window.**
  1. `npm --prefix frontend run build`.
  2. Load the fixture into `private/scratch/assistant/window-data`, through a scratch script that calls `load_fixture`.
  3. Start Ollama, then `uv run python -m evra run --data-dir private/scratch/assistant/window-data`.
  4. Drive:
     - the chord;
     - each starter;
     - a list answer, then a tick and its Undo;
     - a topic answer, then an absent one, then Ask in General;
     - a General answer, with Stop and Regenerate Shorter;
     - opening another chat while one streams;
     - Don't save;
     - rename and delete with Undo;
     - the "with" control's Rename everywhere and Remove on a scratch person;
     - the Promises page and the Ask tab, unchanged.
  5. Capture only the Evra window, look, and delete each capture.
  6. Confirm the log in that data folder holds no question, answer or title at INFO.
  7. Close the window, and stop Ollama.
- [ ] **Step 4: The docs.**
  - **BUILD.md:**
    - §2 D14: People becomes labels; "Remove from all meetings" replaces "Forget this person";
    - §3: Phase 1 gains the Assistant, Q5 and S3;
    - §7.10: one list now spans the Promises page and the Assistant's list answers;
    - §7.11: the brief lives on as Catch me up in the Assistant;
    - a new §7.12, "The Assistant (`evra/assistant/`, A14–A16, A19–A21; DECISIONS 2026-12-01)";
    - §8.2: the 0005 tables and `due_on`;
    - §8.3: one slot for asking and the assistant;
    - §8.4: screens, with the Assistant in place of People and a person's page;
    - §9.1: assistant failures and refusals;
    - §9.5: the targets;
    - Appendix A: A14, A15, A16, A19, A20 and A21;
    - Appendix B: `AssistantPlan` and `AssistantAnswer`.
  - **DECISIONS.md:** "The Assistant, step 1 measured", with the tables. Add forward pointers from the eleven step 0 entries where the build changed a detail.
  - **PROGRESS.md:** an entry with the commit hashes.
  - **BACKLOG.md:**
    - done promises in list answers;
    - "Look deeper" chips (S19, step 2);
    - search and export (step 2);
    - Think first (S21, step 2);
    - instructions (S11, step 2);
    - the cards for proposed actions (S12, step 3).
  - **CLAUDE.md:** `uv run python tools/bakeoff_assistant.py gemma4:12b [--plans] [--questions] [--check]` (needs Ollama, except `--check`).
- [ ] **Step 5: Check, commit and push.** `uv run python tools/check.py` → PASS. Commit `docs: the Assistant page, measured; BUILD.md, decisions and progress` and push.
- [ ] **Step 6: The review.** A whole-branch review on the most capable model, one fix wave, then a scoped re-review. Merging into `develop` waits for the owner.
