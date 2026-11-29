# Follow-ups after L1–L7 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (native, chosen for this plan) or superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix the window and app bugs Plan C's final review left (BACKLOG), add its three missing tests, and make the prep brief raise open promises one to a point from the notes it reads, measured on gemma4:12b before it replaces A13 v1.

**Architecture:** Four small fixes, each in the file that owns the behaviour: `usePeople.ts` (the Undo hold), `usePersonPage.ts` and `PersonView.tsx` (the page read), `MeetingView.tsx` (the time tab), and `JobSlot` with `MeetingService` (the note job). Then A13 v3, measured against v1 on the same synthetic data with the app's own `write_brief`, replaces v1 only if it passes all five tests. Its rule 4 has no promise list, so the prompt is bounded by the three notes it reads.

**Tech Stack:** React 19, TypeScript and Vitest 5. Vitest's fake timers fake `performance.now()` too, and keep it steady under `vi.setSystemTime`: pending timers keep their delays and `performance.now()` doesn't jump (read in `vitest/dist/chunks/index.m3L2HgmY.js`, `setSystemTime` and `hrtime`). Python 3.12 with pytest. gemma4:12b in Ollama, for the measurement only.

**Spec:** BACKLOG.md, in "Promises and people, later (2026-11-28)" (the entries each task names) and "Steno pad follow-ups" (the time tab). DECISIONS.md "Prep brief (A13)", "Asking and the brief wait for a note job" and "Promises page". BUILD.md §7.11 and Appendix A (A13).

## Global Constraints

- Work on branch `follow-ups`, made from `develop` (`fd28d23`). Nothing is merged into `main`, or into `develop`, without the owner.
- `uv run python tools/check.py` passes before every commit. Commits are Conventional Commits, pushed to `origin follow-ups`, with no force-push. Makilesh is the only author: no Co-Authored-By and no "Generated with" line.
- Never log a name, a note, a point or a promise's text above DEBUG. Content goes only as keyword values.
- Use synthetic data only: `.data/task4-fix-a13` for the measurement and `.data/task4-window` for the window. Never the owner's `.data`.
- `useEvra.ts` is already past the ~500-line guide at 534 lines, so add nothing to it. New window text goes in `frontend/src/strings.ts`.
- No microphone capture or sound in any check (RB59). Captures are of the test window only, and are deleted after looking.
- Start Ollama only for Task 5's measurement and the window check, then stop it.

## Review Focus

1. A promise ticked done while the clock steps back or forward leaves 5 s after the tick, not before and not after. Another read of the list during the hold doesn't let it go early.
2. A brief that lands while a `person_page` read is in flight is the brief the page shows afterwards.
3. A page that couldn't be read says so. The sentence goes once a read succeeds or another person's page opens.
4. A note job asked for while a question or a brief runs calls no model until the slot is free. It never waits forever: closing the app ends the wait, and a slot held past the cap is waited out no longer.
5. A person with many 1:1s and hundreds of open promises gets a brief prompt no bigger than its three notes allow.

---

### Task 1: The Undo hold on a steady clock

BACKLOG "The Undo timer after the clock steps back".

**Files:** Modify `frontend/src/usePeople.ts` (the hold: `settled`, `refreshPromises`, the Undo-time effect, `showPromiseStatus`). Test `frontend/src/usePeople.test.tsx`, or the PromisesView test where holds are tested now.

- [ ] Write the failing tests:
  - `a promise done leaves 5 s after the tick when the clock steps back`: fake timers, tick Done, advance 1,000 ms, `vi.setSystemTime(Date.now() - 60_000)`, advance 4,000 ms (and let the re-read answer without the promise). The row is gone.
  - `a re-read after the clock steps forward keeps the row until its 5 s`: tick Done, advance 1,000 ms, `vi.setSystemTime(Date.now() + 60_000)`, emit `promises.changed` (a read without the promise). The row still shows with Undo. After 4,000 ms more it is gone.
- [ ] Run them: the first fails, because the row is never let go.
- [ ] Time holds with `performance.now()` in all four places. `Held.undoEnds` becomes "when the Undo time ends, on the page's steady clock (`performance.now()`)". The day labels keep `Date.now`.
- [ ] Run the frontend tests, then the full check, then commit: `fix(ui): a promise's Undo time runs on a steady clock`.

### Task 2: The person page reads again when a brief lands, and says when it can't be read

BACKLOG "A brief can be overwritten by a `person_page` read already in flight", "A failed `person_page` read is silent" and "Three missing tests" (two of the three).

**Files:** Modify `frontend/src/usePersonPage.ts`, `frontend/src/components/PersonView.tsx`, `frontend/src/strings.ts`, and the wiring that passes `promisesUnread` to PersonView (`App.tsx`). Test `frontend/src/components/PersonView.test.tsx`, `frontend/src/components/PeopleView.test.tsx`, and the hook's tests (`usePeople.test.tsx`).

- [ ] Write the failing tests:
  - Hook: open a page (the read answers); start another read that stays pending (`meeting.renamed`); emit `brief.updated` written with brief B; then answer the pending read with the old page. The page shows B.
  - Hook: a read that fails leaves `personPageUnread` true while the page is null. A later read that answers, or opening another person, makes it false.
  - PersonView: with `pageUnread`, the page shows `strings.personPageUnread`.
  - PersonView, missing test: with `promises` null and `promisesUnread`, the page shows `strings.promisesUnread` under Open promises.
  - PeopleView, missing test: with `promises` null and `promisesUnread`, the list says `strings.promisesUnread` (read PeopleView for where it shows it).
  - PersonView, missing test: press Write a brief, then rerender with the status `writing`, then with no status and a page whose brief has points. The focus is on Write again.
- [ ] Run them and see them fail. The missing tests may already pass, since they cover code that exists: then say so in the commit.
- [ ] On `brief.updated` written for the open person, keep the patch so the brief shows at once, and read the page again (`loadPersonPage`). The read bumps `reads.current`, so a read started before it is dropped when it answers.
- [ ] Add `pageFailed` state, with `personPageUnread = personPage === null && pageFailed`. Only the newest read for the open person sets it, true on a failure and false on an answer. Opening another person's page clears it. PersonView takes `pageUnread` and shows one muted sentence under the name (the `Muted` row): `personPageUnread: "Evra couldn't read this page. Open it again to try once more."`.
- [ ] Run the frontend tests, then the full check, then commit: `fix(ui): the person page reads again when a brief lands, and says when it can't be read`.

### Task 3: A time tab leaves the focus on the Transcript tab

BACKLOG "Steno pad follow-ups": jumping from a time tab leaves the focus on the page body.

**Files:** Modify `frontend/src/components/MeetingView.tsx` (`cite`, `jump`). Test `frontend/src/components/MeetingView.test.tsx`.

- [ ] Write the failing tests:
  - A note point's time tab opens the transcript with the Transcript tab focused (`document.activeElement` is the tab with `aria-selected="true"`).
  - An answer point's time tab on the Ask tab does the same.
- [ ] Run them: they fail, because the focus is on `document.body`.
- [ ] `cite` and `jump` set a ref. An effect on `tab` focuses the selected tab when the ref is set and the tab is `transcript`, then clears the ref. This is the `focusTab` pattern, so a jump lands where opening from a promise does.
- [ ] Run the frontend tests, then the full check, then commit: `fix(ui): a time tab leaves the focus on the Transcript tab`.

### Task 4: A note job waits for a question or a brief

BACKLOG "A note job while a question or a brief runs".

**Files:** Modify `src/evra/services/ask.py` (`JobSlot.wait_free`), `src/evra/services/meetings.py` (a `slot` parameter, and the wait at the start of `_note_job`) and `src/evra/app.py` (make `slot` before `MeetingService`, then pass it). Test `tests/unit/services/test_ask_service.py` (or a JobSlot test beside it) and `tests/unit/services/test_meeting_service.py`.

**Interfaces:**
- Produces `JobSlot.wait_free(timeout: float) -> bool`. It returns at once when no question or brief holds the slot or the app is closing, else waits until `release()` or `close()`, or until `timeout` seconds pass. It returns True when the slot is free or closing, and False on the timeout. `release()` and `close()` notify the waiters, using a `threading.Condition` on the slot's lock.
- `MeetingService(..., slot: JobSlot | None = None)`: with no slot there is nothing to wait for, as in the tests today.

- [ ] Write the failing tests:
  - `wait_free` is True at once when the slot is free. While another thread holds it, it waits until `release()`. `close()` ends a wait. With the slot held, `timeout=0.05` returns False.
  - MeetingService: with the slot taken, `write_note` returns ok and the state is `processing`, but the fake provider gets no chat. After `slot.release()` the note is written (`note.ready`).
  - The same after Stop, if the harness's fake recording allows it cheaply. Otherwise one test covers both, since `_note_job` is the one place both reach.
- [ ] Run them: they fail, because there is no `wait_free` and no wait.
- [ ] `_note_job` first calls `self._slot.wait_free(self._settings.llm.ask_timeout_s)` (180 s by default, a question's or a brief's longest wait), when there is a slot. Log the wait with its seconds, then go ahead. (As built after the review: `JobSlot.wait_free` returns why the wait ended and logs `job_slot_waited` or `job_slot_wait_gave_up`, and on `closing` the job writes nothing.) No question or brief can take the slot meanwhile: both refuse with `note` while the state is `processing`.
- [ ] Run the Python tests, then the full check, then commit: `fix(notes): a note job waits for a question or a brief to finish`.

### Task 5: The brief raises promises one to a point, from the notes it reads (measured)

BACKLOG "A brief that picks the promises worth raising" and "A brief's open promises are unbounded".

**Files:** Scratch: `private/scratch/follow-ups/a13_brief_v3.md` and a copy of `private/scratch/plan-c/task4-fix/a13_measure.py`. Then, if v3 is kept, modify `src/evra/llm/prompts/a13_brief.md`, `src/evra/notes/brief.py`, `src/evra/services/people.py` and `frontend/src/strings.ts` (the `too_long` text). Test `tests/unit/notes/test_brief.py` and `tests/unit/services/test_people_service.py`.

- [ ] **Measure first.** v3 changes A13's user message only:
  - Rule 1: two to six points, in order. First the open promises most worth raising, at most three, one promise to a point, each saying who owes it (the owner or `{person}`), what, and by when if the notes say. One of them is `{person}`'s when they have one open. Then what changed since the meeting before, when there is one. Then what they said they would come back to, and the questions still open.
  - Rule 4: no list. In the notes, "You:" and "Them:" lines are the open promises, the owner's and `{person}`'s. The owner sees every open promise beside the brief, so a point names only one.
  - Run it with the app's own `write_brief` and `OllamaProvider` on `.data/task4-fix-a13` (two synthetic 1:1s, 21 open promises): one warm-up v1 call that is not counted, then v1 and v3 alternating, three runs each.
- [ ] **Keep v3 only if it passes all five tests over its three runs:**
  - (a) every brief has a point on what the other person owes;
  - (b) every brief has a point on what changed since the meeting before;
  - (c) no more points dropped than v1;
  - (d) no point names more than one promise;
  - (e) a median time of at most 1.2 × v1's.

  If it misses one, allow one adjustment and three more runs, as RC18 did. If it still misses, v1 stays and rule 4's list is bounded instead: only the promises of the meetings read, at most 20, with "and N more".
- [ ] **If v3 is kept:**
  - Write the failing tests: `brief_messages` renders `a13-v3` with no promise list. A person with 40 linked 1:1s, each with 30 open tasks, gets a prompt within three notes' bound (`3 × 2 × NOTE_CHARS` characters plus the prompt's own text). `_Job` and `write_brief` take no open items.
  - Make them pass: the prompt file becomes `a13-v3`, the `open_items` parameter and `open_items()` go, and `brief_started` logs the meetings only.
  - The `too_long` text drops "and open promises", since ticking can't shorten the notes: `"The notes of your 1:1s with them are too long for the model's settings."`.
- [ ] Missing test: `_record_kinds` with a removed template id returns every kind in the kinds' own order.
- [ ] Run the Python tests, then the full check, then commit: `feat(brief): a point for each promise worth raising, from the notes it reads (A13 v3)`, or `fix(brief): …` for the bounded fallback.

### Task 6: Docs, then the whole-branch review and the window

**Files:** DECISIONS.md, BACKLOG.md, PROGRESS.md, and BUILD.md §7.11, Appendix A (A13) and the `prompt_version` line.

- [ ] DECISIONS:
  - an entry for the note job's wait ("The reverse is not covered" becomes covered);
  - an entry for A13 v3 with its measured table, or v1 kept with the bound;
  - "Prep brief (A13)"'s consequence on unbounded promises, now settled.
- [ ] BACKLOG: take out the entries done here and keep the rest.
- [ ] PROGRESS: a new top entry for 2026-11-29 follow-ups.
- [ ] Commit: `docs: …`. Then a fresh reviewer on the most capable model reviews the whole branch (`develop..follow-ups`), followed by one fix wave.
- [ ] Window check: build the UI and open the test window on `.data/task4-window`.
  - A note's time tab leaves the focus on the Transcript tab.
  - Tick a promise and Undo it.
  - With Ollama started, Write a brief on Morgan Hale's page: one promise to a point, and the focus back on Write again.
  - Close the window, stop Ollama and delete the captures.
