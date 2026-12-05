# The welcome inside the main window: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** On first run, Evra opens one window, its main one. The welcome (cover, name and theme, microphone check, AI setup) shows in it as a card over the dimmed app, and the name box starts with the name Windows has for the owner.

**Architecture:** Python stops opening a separate frameless welcome window: `open_main_window` opens the main window only, and the bridge loses its window calls (`open_app`, `page_ready`, `minimize_window`, `close_window`). The page decides: while setup is not behind the owner, `App` renders the app as usual but `inert`, with `WelcomeCard` over it. `WelcomeCard` is today's `WelcomeWindow` without its window chrome. It is a modal dialog in a full-window scrim, sharing the app's `useSetup`, and it leaves with a fade when setup is done or put off. N1 adds `BridgeApi.guess_owner_name()`, backed by `GetUserNameExW(NameDisplay)`, which the name step uses to fill an empty box.

**Tech Stack:** Python 3.12, pywebview 6.2.1 (WinForms/WebView2), ctypes (secur32); React 19 + TypeScript, Tailwind v4, Vitest + Testing Library; pytest.

**Spec:**
- The owner chose W2 and N1 on 2026-12-06, after comparing four placements. The evidence: of 27 apps surveyed, first-run setup almost always runs inside the main window; a separate window appears only for a precondition; no platform guide recommends one.
- Step 1 of Task 3 records this in DECISIONS.md, "The welcome moves inside the main window (2026-12-06)", and in DESIGN.md, "Welcome card". Both are the spec from then on.

## Global Constraints

- Evra opens no network listener. pywebview gets only `file://` or the dev-server URL (`is_local_url` refusal stays).
- **Names:** never log names or other content above DEBUG. The log gets whether there is a name, never the name.
- **Product names** (Evra) only via `APP_NAME` / `strings` (`${APP}`), never typed in components.
- **Flat Pad Rule (DESIGN.md):** no drop shadows. The card stands out by the dimmed app around it and a 1px `--chip-edge` ring. Record this as the rule's one sanctioned exception.
- **Motion:** easing `var(--ease-out)`. Anything longer than 140ms goes inside `prefers-reduced-motion: no-preference`. The card must still close when no `animationend` ever fires (jsdom, reduced motion).
- **Checks:** `.venv/Scripts/python.exe tools/check.py` passes before every commit.
- **Commits:** Conventional Commits, author Makilesh only (no co-author lines). Push to `first-run-setup` at the end. Never force-push.

## Review Focus

1. **Small windows** (the 720×480 minimum, or a 150% laptop screen giving about 1280×640): the card shrinks to the window less 24px a side. Its sheets scroll and the cover stays readable. Checked in the real window in Task 5 (CSS is outside jsdom).
2. **Focus:** focus goes into the card on open and cannot reach the app behind (`inert`). After the card leaves, focus lands on the app's greeting. Test in Task 3: `the app behind can't be used until the welcome leaves`.
3. **Global shortcuts** (Ctrl+, Ctrl+J, Esc) while the card shows must not change the page behind. Test in Task 3: `keeps the app's shortcuts off while the welcome shows`.
4. **Leaving without an animation:** the card must close on a timer when `animationend` never comes. Test in Task 3: `leaves for the app once setup is put off` (jsdom runs no CSS animations).
5. **Windows' name is not a name:** for an email (Microsoft account), `DOMAIN\user`, nothing, or an error, no guess is offered. A saved or typed name is never replaced by the guess. Tests in Tasks 2 and 4.

---

### Task 1: One window (Python)

**Files:**
- Modify: `src/evra/ui/window.py`: replace `AppWindows` and `open_windows` with `open_main_window`. Drop `CHIP_*`, `WELCOME_SIZE`, `MAIN_*_WAIT_S`, `WindowKind`, `Place`, and the `kind` parameters. Keep `centred`, `place_window` (simplified) and the URL and background helpers.
- Modify: `src/evra/app.py`: `WindowOpener` and `run_app` lose `windows` and `first_run`; `App` loses `windows`; `build_app` no longer makes `AppWindows`.
- Modify: `src/evra/bridge/api.py`: delete the `Windows` protocol, the `windows` parameter and `_windows`, and `open_app`, `page_ready`, `minimize_window` and `close_window`.
- Test: `tests/unit/test_window.py`, `tests/unit/test_app.py`, `tests/unit/test_bridge.py`.

**Interfaces:**
- Produces: `open_main_window(*, url: str, api: BridgeApi, bus: EventBus, debug: bool, storage_dir: Path, theme: Theme, webview: Any = None, place: Callable[[Any], None] = place_window) -> None`; `place_window(window: Any) -> None` (centres on its screen's work area, as before with `size=None, near=None`); `window_background(theme, *, windows_dark=...) -> str` (pad colours only); `themed_url(url, theme) -> str` (`#theme=` only).

- [ ] **Step 1:** Update the tests.
  - Delete the welcome-window tests: `test_window.py` 194, 249–355; `test_bridge.py` 454–475; `test_app.py` 88.
  - Rename `test_after_setup_the_main_window_opens_first` to `test_evra_opens_its_main_window`. It asserts one `create_window` call with `min_size=(720, 480)` and no `frameless`.
  - Point the placement tests at `open_main_window(place=...)`.
  - Change the fake openers in `test_app.py` to the new keyword set.
  - Add to `test_window.py`: `test_the_page_is_never_told_it_is_a_welcome_window`, which asserts `themed_url(url, "dark")` gives exactly the fragment `theme=dark`.
- [ ] **Step 2:** Run `.venv/Scripts/python.exe -m pytest tests/unit/test_window.py tests/unit/test_app.py tests/unit/test_bridge.py -q`. Expected: FAIL (ImportError: `open_main_window`).
- [ ] **Step 3:** Make the code changes listed under Files. `before_show` still calls the placement through a guard that logs `window_not_placed` with the error type and lets the window open.
- [ ] **Step 4:** Run the same command. Expected: PASS. Then run `ruff check`, `ruff format --check` and `mypy`: clean.
- [ ] **Step 5:** Commit: `refactor(window): Evra opens one window; the welcome moves into it`.

### Task 2: The name Windows has (Python, N1)

**Files:**
- Modify: `src/evra/bridge/api.py`, beside `open_windows_settings`: add `windows_display_name()`, the `BridgeApi(name_guesser: Callable[[], str] = windows_display_name)` parameter, and `guess_owner_name()`.
- Test: `tests/unit/test_bridge.py`.

**Interfaces:**
- Produces:
  - `windows_display_name() -> str`: `GetUserNameExW(3 /* NameDisplay */)` via `ctypes.WinDLL("secur32", use_last_error=True)`. Ask the size first (expect ERROR_MORE_DATA, 234), then read. `""` off Windows or on any failure.
  - `BridgeApi.guess_owner_name() -> {"name": str}`: the guess tidied by `clean_owner_name`. `""` when there is none, when it holds `@` or `\`, when `clean_owner_name` refuses it, or when the guesser raises (log `owner_name_not_guessed`, error type only).

- [ ] **Step 1:** Write the tests.
  - `test_the_name_windows_has_is_offered_tidied`: the guesser gives `"  Sam   Rivera "` and the reply is `{"name": "Sam Rivera"}`.
  - `test_no_name_is_offered_unless_windows_has_a_real_one`: for `""`, `"sam@outlook.com"`, `"PC\\sam"`, a 200-character name and a guesser raising `OSError`, the reply is `{"name": ""}` each time, and no name text appears in the captured log.
  - `test_windows_display_name_is_empty_off_windows`: monkeypatch `sys.platform` to `"linux"` and expect `""`.
- [ ] **Step 2:** Run `.venv/Scripts/python.exe -m pytest tests/unit/test_bridge.py -q -k "name"`. Expected: FAIL (no attribute `guess_owner_name`).
- [ ] **Step 3:** Implement as in Interfaces. Proven by `spikes/display_name/display_name_spike.py` on the dev PC: NameDisplay gives the account's full name; the login name differs.
- [ ] **Step 4:** Run it again. Expected: PASS.
- [ ] **Step 5:** Commit: `feat(bridge): offer the name Windows has for the owner`.

### Task 3: The welcome card (page)

**Files:**
- Modify: `DECISIONS.md` (new entry; mark "A welcome window opens first" superseded) and `DESIGN.md` ("Welcome window" becomes "Welcome card"; add the exception to Elevation and Don'ts; update the motion line).
- Rename: `frontend/src/components/WelcomeWindow.tsx` to `WelcomeCard.tsx`, and `WelcomeWindow.test.tsx` to `WelcomeCard.test.tsx` (`git mv`).
- Modify: `App.tsx`, `main.tsx`, `components/SetupView.tsx`, `strings.ts`, `bridge.ts`, `test/fakeApi.ts`, `index.css`, `App.test.tsx`, `components/SetupView.test.tsx`.
- Delete: `windowKind.ts` and `windowKind.test.ts` (move its `tidyName` test to a new `ownerName.test.ts`).

**Interfaces:**
- Consumes: the bridge from Task 1 (no window calls).
- Produces: `WelcomeCard({ setup, name, theme, onTheme, onNamed, onClosed }: { setup: Setup; name: string; theme: Theme; onTheme: (theme: Theme) => void; onNamed: (name: string) => void; onClosed: () => void })`. `WelcomeFrame` becomes `{ name: string; onBack: () => void }`. `JourneyRail` makes `steps` and `finePrint` required and drops `dragged`. `SetupView`'s first-run rail branch is deleted: `App` and the setup tests render `SetupPage` directly.

- [ ] **Step 1:** Write the DECISIONS and DESIGN records.
  - **Card:** `min(920px, 100%)` by `min(620px, 100%)` inside a scrim with 24px padding; 12px radius; `--pad` ground; `box-shadow: 0 0 0 1px var(--chip-edge)` (a line, not depth).
  - **Scrim:** fixed, z 40; `--scrim` is ink at 45% (light) or black at 55% (dark), with `backdrop-filter: blur(6px)`; shown at once, never faded in, so the app never flashes undimmed.
  - **Card motion:** it enters with `.enter` and leaves by fading the scrim out over 260ms while the card rises 6px; a 400ms timer closes it when no animation runs.
  - **Removed:** the window's own buttons and drag regions; the `mt-10` strip (a welcome sheet starts at `pt-[30px] short:pt-5`, like any sheet, and keeps its top fade).
  - **Narrow cards:** at 860px and below the cover pads 32px with a 28px gap; the cover name is `text-[clamp(5.5rem,11vw,7.5rem)]`.
- [ ] **Step 2:** Write the failing tests.
  - **In `WelcomeCard.test.tsx`** (adapted from the window's tests):
    - delete the four window-only tests (own buttons, bridge-down banner, window not opened twice);
    - `is a dialog over the app`: `getByRole("dialog", { name: "Welcome to Evra" })` has `aria-modal="true"`;
    - `leaves for the app once setup is put off`: Set up later calls `skip_setup`, then `onClosed` is called once (fake timers, 400ms);
    - `leaves for the app, by name, when setup is done`: the done page reads "Evra is ready, Sam", Start using Evra calls `setup_state`, then `onClosed`.
  - **In `App.test.tsx`:**
    - delete the `page_ready` test;
    - `the app behind can't be used until the welcome leaves`: with `setup_state` done false, the dialog shows and the rail's Record button sits inside an `[inert]` ancestor; after Set up later, there is no dialog, no `[inert]`, and the focus is on the greeting heading;
    - `keeps the app's shortcuts off while the welcome shows`: Ctrl+, leaves the dialog showing and Settings unopened.
- [ ] **Step 3:** Run `npm --prefix frontend run test -- --run`. Expected: FAIL (`WelcomeCard` missing).
- [ ] **Step 4:** Implement.
  - **`App`:** set `const [welcomeOpen, setWelcomeOpen] = useState<boolean | null>(null)` once, as setup first loads (`!setup.state.done`), with the render-time update the codebase already uses. While it is open:
    - the app grid gets `inert`;
    - `onKey` returns early;
    - `WelcomeCard` renders beside the grid, given `state.settings?.owner_name ?? ""`, `state.settings?.theme ?? initialTheme()`, `setTheme`, `reloadSettings` (as `onNamed`) and `onClosed`.
  - **`onClosed`:** `setWelcomeOpen(false)`, then focus the greeting `h1` (`tabIndex={-1}`, via a ref).
  - **Strings:** add `welcomeLabel` (`Welcome to ${APP}`); replace `openApp` with `startUsing` (`Start using ${APP}`); delete `windowMinimize`, `windowClose`, `openingApp`, `appNotOpened`, `appNotOpenedHint`, `closeWithKeys` and `setupJourney`.
  - **CSS:** remove `html[data-window="welcome"]`; add `.welcome-scrim`, `.welcome-card`, `--scrim` and the leave keyframes as in Step 1.
- [ ] **Step 5:** Run the frontend lint, typecheck and test: all pass. Then run `.venv/Scripts/python.exe tools/check.py`: pass.
- [ ] **Step 6:** Commit: `feat(welcome): the welcome is a card inside the main window`.

### Task 4: The name box starts with Windows' name (page, N1)

**Files:** Modify `components/WelcomeCard.tsx` (`NameStage`), `strings.ts`, `bridge.ts`, `test/fakeApi.ts`. Test: `components/WelcomeCard.test.tsx`.

**Interfaces:** Consumes `guess_owner_name(): Promise<{ name: string }>` (Task 2). Add the bridge type `OwnerNameGuess` and the fake (`{ name: "" }` by default).

- [ ] **Step 1:** Write the tests.
  - `offers the name Windows has, selected, when none is saved`: the guess is `"Sam Rivera"`. The field holds it with the whole text selected (`selectionStart` 0, `selectionEnd` 10), the help line reads `nameFromWindows`, and Continue saves `"Sam Rivera"`.
  - `never puts Windows' name over a saved or typed one`: with a saved name, `guess_owner_name` is not called. With text typed before the guess resolves, the typed text stays.
- [ ] **Step 2:** Run `npm --prefix frontend run test -- --run WelcomeCard`. Expected: FAIL.
- [ ] **Step 3:** Implement in `NameStage`.
  - When `saved` is empty, ask once. Fill the draft only while it is empty (functional update), mark it guessed (a ref), and select the field's text in an effect.
  - If a saved name arrives later, it replaces a draft that is still the guess.
  - Add `nameFromWindows`: "This is your name in Windows. Keep it or change it: it stays on this PC."
- [ ] **Step 4:** Run the frontend tests, then `tools/check.py`. Expected: PASS.
- [ ] **Step 5:** Commit: `feat(welcome): the name box starts with the name Windows has`.

### Task 5: Records, the real window, push

**Files:** `BUILD.md` §8.4 (Onboarding row), `BACKLOG.md` ("The welcome window, later"), `PROGRESS.md` (new dated entry), `.impeccable/surfaces/frontend-src-app-tsx.md` (the extension note).

- [ ] **Step 1:** Update the four records to the card. Any BACKLOG item that only made sense for a second window is closed.
- [ ] **Step 2:** Build (`npm --prefix frontend run build`). Run the private real-window driver on a fresh data folder, capturing Evra's own window only:
  - the cover, name (with the guess), microphone (opened about 3s, nothing kept), setup, light and dark;
  - Set up later, then the card leaving;
  - the same at 720×480.

  Read the captures, fix what they show, then delete them.
- [ ] **Step 3:** Run `tools/check.py`: pass. Commit: `docs: the welcome is a card in the main window`. Push to `first-run-setup`.
