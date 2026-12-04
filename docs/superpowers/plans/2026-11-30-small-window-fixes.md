# Small window fixes: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Six window fixes from BACKLOG.md:
- focus rings that appear at once;
- the product name only in `src/evra/constants.py`;
- no Vite warning, and the tests type-checked apart from the app;
- the meeting Title editor on `useInlineEdit`;
- `useEvra.ts` under the size guide;
- a meeting's tab strip that fits at every width.

**Architecture:**
- **The focus ring:** every element carries its colour at rest, so focus only turns the ring on. `transition-colors` then has nothing to animate.
- **The name:** the frontend build reads it from `constants.py`, through Vite's `define` and an index.html transform.
- **The tick queue and the question merging** move out of `useEvra.ts` into a hook and a module of their own.
- **The tab strip** becomes container-aware:
  - the head above a meeting is a size container;
  - its tab gap narrows, and Copy as Markdown folds to its icon, when the strip is too narrow for them.

**Tech Stack:** React 19, TypeScript 6, Tailwind v4.3, Vite 8, Vitest 5. No new dependency.

**Spec:** BACKLOG.md:
- the M0 lines "Frontend: take the product name from `app_info` / constants" and "`vite.config.ts`: `import.meta.dirname`";
- "Promises and people, later": "The meeting Title keeps its own editor", "`useEvra.ts` is 534 lines", "The meeting's tab row at 720 px" and "Focus rings fade in".

The owner picked these as "the small window fixes" (2026-11-30, "solve those"). DESIGN.md's "Meeting view" also applies.

## Global Constraints

- **No new dependency.**
- **Strings** live in `frontend/src/strings.ts`, and the product name lives only in `src/evra/constants.py` (BUILD.md header, CLAUDE.md "Names").
- **Size:** files stay under about 500 lines.
- **What doesn't change:**
  - the tab strip's look at wide widths (DESIGN.md "Meeting view": 28px between tabs, Copy pushed to the end, the rule fixed);
  - every focus ring's colour, width and offset.
- **Commits:** `uv run python tools/check.py` passes before each commit. Conventional Commits, with no attribution lines. Push the branch `small-window-fixes`, never `main`.

## Measured (2026-11-30)

My test window on synthetic data (`.data/task4-window`), at 150% scaling, read through UI Automation:
- **Widths:** the tabs are Note 35.3, Transcript with its count 137.3, Ask 28.0 and My notes 66.7 CSS px. Copy as Markdown is 163.3.
- **Today's strip:** with the flex spacer it needs 570.6 px.
- **At the smallest window** (705 CSS px of client), the strip is 426 px, and Copy's right edge is 142 px past it.
- **Also cut today:** windows of about 861–922 px. Above 860 the rail and gutter widen, so the strip is 509–570 px there.

## Review Focus

1. **A ring a component draws itself** (Done's box in `PointRow`, a Settings option card): it appears at once too, and keeps its colour.
2. **The tab strip at every width,** from the smallest window up, with a four-digit line count: nothing is cut. In the folded Copy, "Copied" and "Couldn't copy" still show, as an icon, and are still read out.
3. **The Title:**
   - a name Python gives the meeting while a rename is being typed never replaces the draft;
   - the Enter that saves never presses the pencil the focus returns to.
4. **The tick queue after the move:** quick ticks still end on what Python last confirmed (RB41), and a promise and its open note still agree.
5. **The test tsconfig:** app code that uses a Node API fails `tsc -b`, and every test still type-checks.

---

### Task 1: Focus rings appear at once

**Files:** Modify `frontend/src/index.css`. Test in `frontend/src/page.test.ts`.

- [ ] **The rule:** in `@layer base`, `* { outline-color: var(--rule); }`, with a comment saying why.
  - `transition-colors` animates `outline-color`.
  - With the colour already there, focus changes only `outline-style`, which doesn't animate.
- [ ] **Test:** `page.test.ts`, "gives every element the ring's colour at rest, so a focus ring never fades in". It matches the rule in the CSS text, as the file's other test does.
- [ ] **Commit:** `fix(ui): focus rings appear at once`.

### Task 2: The product name from constants.py

**Files:**
- Modify: `frontend/vite.config.ts`, `frontend/index.html` and `frontend/src/strings.ts`.
- Create: `frontend/src/globals.d.ts`.
- Test in `frontend/src/strings.test.ts`.
- (As built: the test is `frontend/src/names.test.ts`, which after the review checks every app source outside the tests. The Python strings a user sees took the constant too (`notes/ask_cli.py`, `capture/devices.py`, `llm/ollama.py`, `__main__.py`), with `tests/unit/test_names.py` walking `src/evra`, and `test_ask_cli.py` reading the template literals.)

**Interfaces:** `declare const __APP_NAME__: string`. Vite replaces it at build and test time. index.html's `%APP_NAME%` is replaced at build.

- [ ] **The name in `vite.config.ts`:**
  - read `APP_NAME = "…"` from `../src/evra/constants.py`, and throw if it isn't there;
  - `define: { __APP_NAME__: JSON.stringify(name) }`;
  - a plugin whose `transformIndexHtml` replaces `%APP_NAME%`.
- [ ] **strings.ts:** `const APP = __APP_NAME__`, with every "Evra" in it written as `${APP}`.
- [ ] **index.html:** `<title>%APP_NAME%</title>`.
- [ ] **Test:**
  - it reads the name from `constants.py`;
  - neither `strings.ts` nor `index.html` spells the name out;
  - `strings.bridgeDown` contains it.
- [ ] **Commit:** `fix(ui): the product name comes from constants.py`.

### Task 3: No Vite warning; the tests type-checked apart

**Files:**
- Modify: `frontend/vite.config.ts`, `tsconfig.json`, `tsconfig.app.json` and `src/page.test.ts`.
- Create: `frontend/tsconfig.test.json`.

- [ ] **The warning:** `path.resolve(import.meta.dirname, "./src")`.
- [ ] **`tsconfig.test.json`:** it holds the tests and `src/test`, with `types: ["vite/client", "node"]`. `tsconfig.app.json` excludes them, and `tsconfig.json` references the new file.
- [ ] **page.test.ts:** drop its `/// <reference types="node" />`.
- [ ] **Check:** `npm --prefix frontend run typecheck` passes. A `process.env` read in `src/format.ts`, made on purpose, fails it; then revert it.
- [ ] **Commit:** `build(ui): no Vite warning, and the tests type-checked apart from the app`.

### Task 4: The meeting Title on useInlineEdit

**Files:** Modify `frontend/src/components/MeetingView.tsx`. Test in `MeetingView.test.tsx`.

- [ ] **Title:** use `useInlineEdit`, as `PersonView`'s `NameTitle` does.
  - `save` maps `onRename`'s false to a refusal. With no words of its own, that refusal reads as "Couldn't save that name…".
  - Keep `maxLength={200}`, the label and the look.
- [ ] **Tests:**
  - Escape puts the focus on "Rename meeting";
  - Enter saves, and the focus goes back to the pencil;
  - a refused rename keeps the input open, `aria-invalid`, with "Couldn't save that name. Try again, or press Escape to keep the old one.";
  - an empty name says "Type a name, or press Escape to keep the old one." and never calls `onRename`;
  - a rename that throws reads as not saved.
- [ ] **Commit:** `fix(ui): the meeting title's editor gives the focus back and says why it refused`.

### Task 5: useEvra under the guide

**Files:**
- Create: `frontend/src/useItemStatus.ts` and `frontend/src/questions.ts`.
- Modify: `frontend/src/useEvra.ts`.

**Interfaces:**
- **`useItemStatus.ts`:**
  - `noteItem(detail, id)` and `withItemStatus(detail, id, status)`;
  - `useItemStatus(statusOf, show)`, which returns `setItemStatus(id, status): Promise<boolean>`.
  - `statusOf(id)` gives the status shown now. `show(id, status, saved)` shows a status at once (`saved` false), then what Python confirmed (`saved` true).
- **`questions.ts`:** `later`, `withQuestion`, `Heard`, `hear` and `withHeard`, moved as they are.

- [ ] **Move them,** with no change in behaviour. `useEvra.ts` ends well under 500 lines.
- [ ] **Run** the frontend tests. The tick tests in `useEvra.test.tsx` and `PromisesView.test.tsx` pass unchanged.
- [ ] **Commit:** `refactor(ui): the tick queue and question merging leave useEvra`.

### Task 6: The tab strip fits at every width

**Files:**
- Modify: `frontend/src/components/MeetingView.tsx`, `components/icons.tsx` and `src/index.css`.
- Test in `MeetingView.test.tsx` and `page.test.ts`.

- [ ] **The container:** the head above a meeting (title, date line, tabs) is a size container, `.meeting-head { container: meeting-head / inline-size; }`.
- [ ] **The end of the strip:** Copy is pushed there by `margin-left: auto`, not by a spacer, which saves a gap.
- [ ] **Narrow strips:**
  - below 35rem, the tabs are 20px apart;
  - below 33rem, Copy shows its icon only. The label is visually hidden (`.copy-label`) and stays its name and its live text.
- [ ] **Copy's icon follows its state:** Copy, Check when copied, and a new `AlertIcon` when the copy failed, at every width.
- [ ] **Tests:**
  - the CSS text has the container, both queries and the auto margin (as built: the CSS text has the container and both queries; after the review, `MeetingView.test.tsx` checks the head's class, Copy's `ml-auto`, `relative` and `min-h-8`, the label's `copy-label`, and the alert icon);
  - Copy's name is "Copy as Markdown", "Copied", then "Couldn't copy", as before.
- [ ] **Commit:** `fix(ui): a meeting's tabs and Copy fit at every window width`.

### Task 7: Docs, the window, the review

- [ ] **Docs:**
  - BACKLOG: remove the six items.
  - DESIGN.md: the tab bar's narrow widths, Copy's icons, and the focus ring's colour at rest.
  - BUILD.md: the frontend reads the name at build.
  - PROGRESS: a new entry.
- [ ] **The window,** on synthetic data:
  - measure the strip at the smallest window, about 900 px, and the default size: nothing cut;
  - Tab onto a rail button: no outline transition (`getAnimations()` in WebView2 isn't reachable, so check the built CSS's `outline-color` rule);
  - rename: Escape and Enter leave the focus on the pencil.
- [ ] **The review:** a whole-branch review on the most capable model, one fix wave, then a scoped re-review.
