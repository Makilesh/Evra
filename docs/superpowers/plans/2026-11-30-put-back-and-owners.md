# Put back and owners: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A promise set aside as "Not a promise" can be found and put back from the Promises page. A prep brief point that names the wrong person as owing a task is dropped. A task owner written as the piece of a name after an apostrophe ("Souza") finds the person.

**Architecture:** Python lists the set-aside promises in the same read as the open ones (`list_promises` gains `set_aside`), so the window still keeps one list. A Set aside section at the foot of the Promises page, collapsed when the page opens, puts a row back through the one tick queue (`set_item_status(id, "open")`). The brief's check gains an owner stage after its word, number and name stages: a point led by one side, whose words fit the other side's task line in the notes it cites better than any of its own side's, is dropped (`owner_swapped`). Owner matching and the name check share one reading of a name's forms (`validate.name_forms`).

**Tech Stack:** Python 3.12 (sqlite3, structlog, pytest), React 19 + TypeScript + Tailwind v4 (Vitest, Testing Library), Ollama gemma4:12b for the measurement only.

**Spec:** BACKLOG.md "Promises and people, later": "Bring back a promise set aside", "A brief point that swaps who owes a task", and "An owner "Souza" for "Anita D'Souza" gets no owner". The owner picked 1.2 of the 2026-11-30 menu ("push develop and continue"). Also BUILD.md §7.5, §7.10 and §7.11, and DECISIONS "Promises page", "The person on the call is a known name" and "Prep brief A13 v3".

## Global Constraints

- Never log a promise, a task, a point, a name or a note above DEBUG. Logs get codes and counts; `brief_written`'s `reasons` gains `owner_swapped`, a count.
- The window keeps one list of promises (RC7). Set-aside rows come from the same `list_promises` read, never from a second call.
- Status changes go through the one tick queue (`setItemStatus` → `set_item_status`). There is no second status call.
- A row set aside from a list stays there for its 5-second Undo, and only then joins the Set aside section. A row never shows in two places.
- Strings live in `frontend/src/strings.ts`.
- Files stay under about 500 lines. `PromiseSections.tsx` is 258 lines, so the section goes in a file of its own.
- Python writes use `newline="\n"`. Use `uv run python -m …`.
- No new dependency and no new model.
- `uv run python tools/check.py` passes before each commit. Conventional Commits, with no attribution lines. Push the branch `put-back-and-owners`, never `main`.

## Review Focus

1. **A Put back that can't be saved:** the row goes back to the Set aside section, as a refused Undo goes back to its row, and nothing stays held for good.
2. **A row set aside from a list while the section is open:** it shows only in its list ("Set aside · Undo") until its 5 seconds end, then only in the Set aside section.
3. **The keyboard after Put back:** the focus moves to the next row's Put back, else the one before, else Show/Hide, else the page title. It never falls to the body.
4. **A brief point led by part of the person's name** ("Morgan:", "Hale:") **or by "Them:":** it counts as theirs.
5. **A point whose words fit tasks of both sides about as well:** it is kept. The check drops only a clear swap.

---

### Task 1: A name's forms, shared by the name check and owners ("Souza")

**Files:** Modify `src/evra/notes/validate.py`, `src/evra/notes/extract.py`. Test in `tests/unit/notes/test_extract.py`.

**Interfaces:**
- **Produces `validate.name_forms(name: str) -> frozenset[str]`:** the forms of a name's words, run through `_base` (lowercase, typographic apostrophe straightened, "'s" off), and of its capitalised pieces. `"Anita D'Souza"` → `{"anita", "d'souza", "souza"}`. `_vocabulary`'s `people` is the union of these.
- **`normalise_owner(owner, names=)`:** "You" and "Them" words are matched first, as before. Otherwise an owner stands for a label when its own forms are a non-empty subset of the label's name's forms.

- [ ] Test `name_forms("Anita D'Souza") == {"anita", "d'souza", "souza"}`.
- [ ] Test that with `{"Them": "Anita D'Souza"}`, each of "Souza", "D’Souza" (typographic apostrophe), "anita" and "Anita D'Souza" maps to "Them", and each of "Rao", "Anita Rao" and "-" maps to None. The existing owner tests stay as they are.
- [ ] Implement, run the notes tests, commit `fix(notes): an owner named by a piece of the person's name finds them`.

### Task 2: The brief drops a point that swaps who owes a task

**Files:** Modify `src/evra/notes/brief.py`. Test in `tests/unit/notes/test_brief.py`.

**Interfaces:**
- **Consumes:** `normalise_owner` (Task 1) and `validate.shared_words`.
- **Produces:** the drop reason `owner_swapped`.

**The rule:**
- **A point's lead** is its text before the first ": ", when that is at most 40 characters and at most 4 words. `normalise_owner(lead, names={"Them": person})` gives the lead's side. A lead with no side ("What changed", "Open question") means no owner check.
- **A source's task lines** are its `- You: …` and `- Them: …` lines, the records `owed` writes. A trailing ` (due …)` is left out of both sides of the comparison.
- **For each side:** the most words (`shared_words`) that the point's text after the lead shares with any one task line, of that side, in the notes the point cites.
- **The drop:** a point is dropped as `owner_swapped` when the other side's best is at least 2 and greater than its own side's best. (As built after the review: only a clear swap, the other side's best at least 2, at least 2 more than its own side's, and at least 60% of the point's content words. The lead is also read after a list marker or in bold, up to 60 characters and 4 words, or as many as the person's name has when it has more.)

- [ ] Test the BACKLOG case. The sources hold "- Them: Request a budget for a laptop refresh" and "- You: Send the IT permissions request (due today)". "You: request the laptop budget" is dropped. "Morgan Hale: request a budget for a laptop refresh", "Morgan: …", "Hale: …" and "Them: …" are kept.
- [ ] Test "You: send the IT permissions request (due today)": kept. "Morgan Hale: send the IT permissions request": dropped.
- [ ] Test that a point with no lead, "What changed: …" and "Open question: …" are not owner-checked.
- [ ] Test that a point sharing as many words with a You line as with a Them line is kept.
- [ ] Test that `brief_written` logs `reasons={"owner_swapped": 1}` and no text, and that a brief whose every point is dropped is "unchecked".
- [ ] Implement, run, commit `feat(brief): a point that names the wrong person as owing a task is dropped`.

### Task 3: Python lists the promises set aside

**Files:** Modify `src/evra/store/items.py` and `src/evra/bridge/api.py`. Test in `tests/unit/test_items_store.py` and `tests/unit/test_bridge_promises.py`.

**Interfaces:**
- **Produces `ItemStore.set_aside_promises() -> list[Promise]`:** the dismissed action items of current notes owned by You or Them, the most recently set aside first (`status_changed_at` descending, then in `open_promises`' order). Both methods share one query.
- **`list_promises()`** returns `{"you", "them", "set_aside"}`. `set_aside` has the same row shape, and its `owner` says which list a row goes back to.

- [ ] Test that a dismissed promise is in `set_aside` and in neither list. Put back open, it is in its list again and gone from `set_aside`.
- [ ] Test that a dismissed task with no owner, and an older note's dismissed copy, are not listed.
- [ ] Test the order: the most recently set aside first.
- [ ] Test the bridge JSON: `set_aside` has the promise's fields, and nothing is logged.
- [ ] Implement, run, commit `feat(promises): list the promises set aside`.

### Task 4: The Promises page's Set aside section, with Put back

**Files:**
- **Modify:** `frontend/src/bridge.ts`, `usePeople.ts`, `components/PromisesView.tsx`, `App.tsx`, `strings.ts`, `test/fakeApi.ts`, `test/fakePeople.ts`, and the tests that build a `PromiseLists`.
- **Create:** `components/SetAside.tsx` and `components/SetAside.test.tsx`.

**Interfaces:**
- **Types:** `PromiseLists.set_aside: OpenPromise[]`, and `Direction = "you" | "them"`.
- **`usePeople` returns `promisesSetAside: OpenPromise[] | null`:** null until listed. It holds the listed set-aside rows, minus any a list still shows and any held with a status other than set aside.
- **`located()`** also finds a set-aside row: its status is "dismissed", and its owner gives the direction. So Put back starts from "dismissed" in the tick queue.
- **PromisesView** takes a `setAside` prop. The sheet wraps both the lists and the section.

**Design:**
- **Where:** at the foot of the sheet, a "Set aside" section. Its caps head is in rule green with a detent, as the other heads are.
- **The toggle:** beside the head, a 13px muted quiet button reading "Show {n}" or "Hide", underlined on hover. It has `aria-expanded` and `aria-controls` (while open), and its names are "Show {n} set aside" and "Hide set aside". The section is collapsed each time the page opens, and left out when nothing is set aside.
- **Rows:** the most recently set aside first.
  - The task is in muted ink, not struck through, after a gap as wide as the Done box.
  - Under it, a 13px muted line: its due date, then "You promised · Put back" or "They promised · Put back". Put back is drawn as Undo is (semibold ink, underlined), and its name is "Put back: {task}".
  - The time tab is on the rule, and the meeting link is on the far side, as on a promise row.
- **Put back:** the row leaves the section, and comes back open in its list in its place once Python has it. The focus goes to the next row's Put back, else the one before, else the toggle, else the page title.

**Strings:** `showSetAside(n)` "Show {n}", `showSetAsideLabel(n)` "Show {n} set aside", `hideSetAside` "Hide", `hideSetAsideLabel` "Hide set aside", `putBack` "Put back", `putBackLabel(text)` "Put back: {text}".

**Tests** (Vitest, through `App` as `PromisesView.test.tsx` runs them):
- [ ] Collapsed: "Show 1 set aside" has `aria-expanded="false"`, and no row shows. With nothing set aside, there is no section.
- [ ] Show lists the rows, the most recently set aside first, each with "You promised · Put back" or "They promised · Put back".
- [ ] Put back calls `set_item_status(id, "open")`. The row leaves the section and is back in its list in its place, the rail's count goes up by one, and the focus is on the next row's Put back.
- [ ] After the last Put back, the section is gone and the focus is on the page title.
- [ ] A row set aside from a list while the section is open (fake timers): it shows only in its list for 5 s, then only in the section.
- [ ] A failed Put back: the row is back in the section, and in no list.
- [ ] Hide removes the rows and keeps the focus on the toggle. The page opened again is collapsed.
- [ ] Implement, run, commit `feat(ui): put back a promise set aside`.

### Task 5: Measure the brief with the owner check

**Files:** a scratch harness, `private/scratch/put-back/a13_owner_check.py` (not committed), on the synthetic copy `.data/task4-fix-a13`, with the app's `PeopleService._job`, `write_brief` and `OllamaProvider`.

- [ ] One warm-up call, then three runs with the check, plus the one-meeting case once. Score A13 v3's five tests, then two more:
  - (f) no kept point leads with the wrong side for the task it names;
  - (g) the check drops no point whose side is right.
- [ ] Each run's seconds sit beside v3's (7.51 s median). The check adds no model call.
- [ ] Record the table in DECISIONS.

### Task 6: Docs, the window, the review

- [ ] **BUILD.md:**
  - §7.10: the bridge's `set_aside`, the Set aside section, and the "no way back yet" sentence replaced;
  - §7.11: the owner check under "Checked like a note".
- [ ] **DESIGN.md:** the Promises section's Set aside part.
- [ ] **DECISIONS.md:** two new entries, with forward pointers from "Promises page" (its "can't be seen or brought back" consequence) and from "The person on the call is a known name" (its "Souza" consequence).
- [ ] **BACKLOG.md:** remove the three items.
- [ ] **PROGRESS.md:** a new entry.
- [ ] **The window,** on synthetic data (`.data/task4-window`): set a promise aside, wait 5 s, then Show 1 and Put back. The row comes back and the count goes up. Ollama stays off.
- [ ] **The review:** a whole-branch review on the most capable model, one fix wave, then a scoped re-review.
