# General mode web answers (keyless) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** When the owner turns on Web answers, the Assistant's General mode plans a lookup with any local model, reads keyless allowed sources (Wikipedia, Wikipedia Current events, Open-Meteo, Frankfurter, links the owner pasted), and streams an answer citing numbered sources the owner can open.

**Architecture:** A new package `src/evra/web/` (HTTP with guards, page text, one module per source, the plan, the gathering). `assistant/reply.py`'s General path gains plan → look up → answer when `Deps.web` is set. Sources are stored in `answer_json["sources"]` and shown under the answer; a bridge method opens a source in the browser.

**Tech Stack:** Python 3.12 stdlib `urllib`, `ipaddress`, `socket`, `concurrent.futures`; `lxml` (BSD-3-Clause); React + TypeScript; pytest; vitest.

**Spec:** `docs/superpowers/specs/2026-12-09-general-web-sources-design.md`

## Global Constraints

- No key, account or signup anywhere. No new dependency but `lxml>=6.0` (already added to `pyproject.toml` on this branch; register with `uv run python tools/license_gate.py --write-register`).
- No compiled dependency that Smart App Control could block; HTTP is stdlib `urllib` only.
- Web answers is **off by default** (`Settings.web_answers: bool = False`); nothing touches the network while it is off. My meetings never calls `evra.web`.
- User-Agent: `f"{APP_NAME}/{__version__} (+{REPO_URL})"` with `REPO_URL = "https://github.com/Makilesh/Evra"` added to `src/evra/constants.py` (names only in constants).
- Per request: 10 s timeout. At most 3 requests at once. The whole lookup stage: 20 s. Page bodies: 2 MB cap, 3 redirects at most, each re-checked.
- Text kept per source: 1,500 words (top Wikipedia page and pages), intros for Wikipedia hits 2–3, up to 15 news items over the last 7 days. All sources together: 6,000 tokens (4 characters a token), cut lowest-ranked first.
- Logs: never a query, place, link or page text above DEBUG. Add `"query", "url", "place", "source"` to `CONTENT_KEYS` in `src/evra/logging_setup.py`.
- Every source text enters a prompt through `as_data` (`evra.notes.context`).
- Python files written by scripts use `newline=""` (repo is `eol=lf`).
- All checks (`uv run python tools/check.py`) pass before every commit; read its summary, never chain the commit through `tail`.

## Review Focus

1. A pasted link to `http://127.0.0.1:11434/...`, `http://localhost`, `http://192.168.1.1`, `file:///C:/`, or a public host that redirects to a private address — refused with `WebError("blocked")`, nothing fetched. (Task 2 tests.)
2. The plan model invents a link that is not in the question — dropped. (Task 4 test.)
3. Stop pressed while sources are being fetched — the reply ends "stopped" within a second, no answer call is made. (Task 6 test.)
4. No network at all (every source raises) — the answer still comes from the model, with reason `web_failed` and no sources. (Task 6 test.)
5. A huge or non-HTML page (PDF, 50 MB) — skipped or capped without reading it all. (Task 2 tests.)

---

### Task 1: The Web answers setting, end to end

**Files:**
- Modify: `src/evra/config.py` (`Settings`), `src/evra/services/meetings.py` (setters), `src/evra/bridge/api.py` (`Control` protocol, `get_settings`, new `set_web_answers`), `frontend/src/bridge.ts` (`SettingsInfo`, `EvraApi`), `frontend/src/components/SettingsView.tsx`, `frontend/src/strings.ts`, `frontend/src/test/fakeApi.ts`
- Test: `tests/unit/test_config.py`, `tests/unit/test_bridge.py`, `frontend/src/components/SettingsView.test.tsx`

**Interfaces:**
- Produces: `Settings.web_answers: bool = False`; `MeetingsService.set_web_answers(on: bool) -> bool`; bridge `get_settings()["web_answers"]: bool`, `set_web_answers(on: bool) -> {"ok": bool}` (non-bool → `{"ok": False}`); TS `SettingsInfo.web_answers: boolean`, `EvraApi.set_web_answers(on: boolean): Promise<{ok: boolean}>`.

- [ ] **Step 1: Failing tests.** `test_web_answers_default_off` (`Settings().web_answers is False`, and a TOML with `web_answers = "yes"` loads as False via a `mode="before"` validator that keeps only real bools); `test_set_web_answers_saves_and_reports` in test_bridge (StubControl records the call; `get_settings()["web_answers"]` reflects it; `set_web_answers("on")` → `{"ok": False}`); API-surface test gains `set_web_answers`. Vitest: `"turns web answers on and off"` — the Settings page shows a switch labelled `strings.webAnswers` with `aria-checked="false"`; clicking it calls `set_web_answers(true)` and shows checked.
- [ ] **Step 2: Run.** `uv run python -m pytest tests/unit/test_config.py tests/unit/test_bridge.py -q` and `npm --prefix frontend run test -- SettingsView` → FAIL (missing field/method).
- [ ] **Step 3: Implement.** A `<Row id="web" title={strings.webAnswers} help={strings.webAnswersHelp}>` between AI models and the meetings folder, holding a `role="switch"` button. Strings, exact: `webAnswers: "Web answers"`, `webAnswersHelp: "General can look things up on Wikipedia, Open-Meteo (weather) and Frankfurter (exchange rates), and read links you paste. Only the search words leave this PC, never your meetings."`, `webAnswersOn: "On"`, `webAnswersOff: "Off"`.
- [ ] **Step 4: Run** the same commands → PASS. Then `uv run python tools/check.py` → all PASS.
- [ ] **Step 5: Commit** `feat(settings): a Web answers switch, off by default`.

### Task 2: Guarded HTTP and page text

**Files:**
- Create: `src/evra/web/__init__.py`, `src/evra/web/http.py`, `src/evra/web/page.py`
- Modify: `src/evra/constants.py` (`REPO_URL`), `src/evra/logging_setup.py` (`CONTENT_KEYS`)
- Test: `tests/unit/web/__init__.py`, `tests/unit/web/test_http.py`, `tests/unit/web/test_page.py`, `tests/unit/test_logging.py`

**Interfaces:**
- Produces (`evra.web.http`): `class WebError(Exception)` with `.code: Literal["blocked", "timeout", "http", "too_big", "not_text", "bad_reply", "offline"]`; `Resolve = Callable[[str], list[str]]` (host → IP strings; default via `socket.getaddrinfo`); `Open = Callable[[urllib.request.Request, float], HttpReply]` (injectable for tests); `@dataclass(frozen=True) class HttpReply: status: int; url: str; content_type: str; body: bytes`; `class WebHttp(*, resolve: Resolve = ..., open_url: Open = ..., timeout_s: float = 10.0, max_bytes: int = 2_000_000, max_redirects: int = 3)` with `get_json(url: str, params: Mapping[str, str | int]) -> Any` and `get_page(url: str) -> HttpReply`; `USER_AGENT: str`; `public_url(url: str, resolve: Resolve) -> bool`.
- Produces (`evra.web.page`): `page_text(body: bytes, content_type: str, *, max_words: int = 1500) -> tuple[str, str]` → (title, text).

- [ ] **Step 1: Failing tests** (`test_http.py`, all with fake `resolve`/`open_url`, no network):
  - `test_refuses_private_and_local_hosts`: for `http://127.0.0.1:11434/api/tags`, `http://localhost/`, `http://192.168.1.1/`, `http://[::1]/`, `http://169.254.169.254/`, `file:///C:/x`, `ftp://example.com/` → `get_page` raises `WebError` with `code == "blocked"` and `open_url` was never called.
  - `test_refuses_a_host_that_resolves_private` (`resolve` returns `["10.0.0.5"]` for `evil.example`) → blocked.
  - `test_redirect_to_private_is_blocked` (first reply 302 Location `http://127.0.0.1/`) → blocked; `test_stops_after_three_redirects` → `WebError("http")`.
  - `test_caps_the_body`: a reply body of 2,000,001 bytes → `WebError("too_big")`; reads at most `max_bytes + 1`.
  - `test_get_page_skips_non_text` (`application/pdf`) → `WebError("not_text")`.
  - `test_sends_the_user_agent` (`Evra/` prefix and `(+https://github.com/Makilesh/Evra)`); `test_get_json_bad_reply` (non-JSON → `"bad_reply"`); timeout → `"timeout"`; `URLError` without a reason of timeout → `"offline"`.
  - `test_page.py`: `test_prefers_main_and_drops_navigation` (HTML with `<nav>Menu items here now</nav><main><h1>Okapi</h1><p>The okapi is a forest giraffe of the Congo.</p></main><footer>…</footer>` → title from `<title>` or first `h1`, text has the paragraph, not "Menu"); `test_caps_words` (3,000 words → 1,500); `test_plain_text_passes_through` (`text/plain`); `test_drops_short_fragments` (blocks under 4 words dropped).
  - `test_logging.py`: `test_web_keys_are_content` — `"query"`, `"url"`, `"place"`, `"source"` are redacted above DEBUG.
- [ ] **Step 2: Run** `uv run python -m pytest tests/unit/web tests/unit/test_logging.py -q` → FAIL (no module).
- [ ] **Step 3: Implement.** Redirects handled by hand (an opener whose redirect handler returns None, then follow `Location` up to 3 times, re-checking `public_url` each time). `public_url`: scheme `http`/`https` only; every address from `resolve(host)` must satisfy `ipaddress.ip_address(a).is_global`; an IP-literal host is checked directly. `ProxyHandler({})` as `evra.llm.ollama` does. Read with `response.read(max_bytes + 1)`. `page_text` with `lxml.html`: drop `script style noscript nav header footer aside form svg iframe button template`; scope = first `article`/`main`/`[role=main]` else body; blocks `p h1 h2 h3 h4 li pre blockquote td`, whitespace collapsed, blocks under 4 words dropped.
- [ ] **Step 4: Run** → PASS; `uv run python tools/check.py` → all PASS.
- [ ] **Step 5: Commit** `feat(web): guarded HTTP and a page's main text`.

### Task 3: The sources

**Files:**
- Create: `src/evra/web/found.py`, `src/evra/web/wikipedia.py`, `src/evra/web/news.py`, `src/evra/web/weather.py`, `src/evra/web/rates.py`, `src/evra/web/pages.py`
- Test: `tests/unit/web/test_sources.py` (+ JSON fixtures inline as dicts)

**Interfaces:**
- Consumes: `WebHttp.get_json`, `WebHttp.get_page`, `page_text`, `WebError` (Task 2).
- Produces (`evra.web.found`): `@dataclass(frozen=True) class Found: tool: Tool; title: str; url: str; site: str; text: str; date: str = ""` and `Tool = Literal["wikipedia", "news", "weather", "rates", "page"]`.
- Produces: `wikipedia.look_up(http: WebHttp, query: str) -> list[Found]`; `news.look_up(http: WebHttp, keywords: str, today: date, *, days: int = 7) -> list[Found]`; `weather.look_up(http: WebHttp, place: str, days: int) -> list[Found]`; `rates.look_up(http: WebHttp, base: str, to: str) -> list[Found]`; `pages.read(http: WebHttp, url: str) -> list[Found]`. Each returns `[]` when nothing matches and raises `WebError` on failure.

- [ ] **Step 1: Failing tests** with a `FakeHttp` that maps (url, frozenset(params)) to canned JSON/pages and records calls:
  - `test_wikipedia_top_page_full_others_intro`: search returns 3 titles → two extract calls (`explaintext=1`, the top title without `exintro`, the other two with `exintro=1`); three `Found(tool="wikipedia", site="en.wikipedia.org", url=fullurl)`; top text capped at 1,500 words.
  - `test_news_keeps_matching_items_newest_first`: day pages `Portal:Current events/2026 December 8` … `/2026 December 2` via `action=parse`; items (`li`, ≥ 6 words) that share a word (case-insensitive, words ≥ 3 letters) with the keywords; at most 15; `date="2026-12-08"`; `url` is the day page's `https://en.wikipedia.org/wiki/Portal:Current_events/2026_December_8`. A day page that errors is skipped, not fatal; all failing raises.
  - `test_weather_geocodes_then_forecasts`: geocoding `name=Chennai&count=1` → forecast with `latitude/longitude`, `daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code`, `current=temperature_2m,weather_code,wind_speed_10m`, `timezone=auto`, `forecast_days=days` clamped 1–7; text lines like `2026-12-09: 24–29 °C, rain chance 40%, light rain`; weather codes in words (WMO table: 0 clear, 1–3 partly cloudy, 45/48 fog, 51–57 drizzle, 61–67 rain, 71–77 snow, 80–82 rain showers, 95–99 thunderstorm); `title="Weather for Chennai, India"`, `site="open-meteo.com"`, `url="https://open-meteo.com/"`. Unknown place → `[]`.
  - `test_rates_reads_frankfurter`: `https://api.frankfurter.dev/v1/latest` `base=USD&symbols=INR` → text `1 USD = 92.54 INR (European Central Bank reference rate, 2026-12-08)`, `date="2026-12-08"`, `site="frankfurter.dev"`.
  - `test_page_reads_a_link`: `pages.read` → one `Found(tool="page", title from page_text, site=host)`.
- [ ] **Step 2: Run** `uv run python -m pytest tests/unit/web/test_sources.py -q` → FAIL.
- [ ] **Step 3: Implement** the five modules (MediaWiki: `https://en.wikipedia.org/w/api.php`, `format=json`, `formatversion=2`; search `srlimit=3`; extracts `prop=extracts|info&inprop=url&explaintext=1`; Current events `action=parse&prop=text&page=…` parsed with `lxml.html`; Open-Meteo `https://geocoding-api.open-meteo.com/v1/search`, `https://api.open-meteo.com/v1/forecast`).
- [ ] **Step 4: Run** → PASS; checks → all PASS.
- [ ] **Step 5: Commit** `feat(web): Wikipedia, current events, weather, rates and pasted links`.

### Task 4: The plan

**Files:**
- Create: `src/evra/web/plan.py`, `src/evra/llm/prompts/a22_web_plan.md`
- Test: `tests/unit/web/test_plan.py`

**Interfaces:**
- Produces: `@dataclass(frozen=True) class WebPlan: wikipedia: tuple[str, ...] = (); news: str = ""; weather_place: str = ""; weather_days: int = 0; rates: tuple[str, str] | None = None; pages: tuple[str, ...] = ()` with property `empty: bool` and `count: int` (number of lookups); `PLAN_SCHEMA: dict`; `plan_web(provider: LlmProvider, *, model: str, question: str, now: datetime, cancel: Cancel) -> tuple[WebPlan, ChatResult]`; `checked(raw: Mapping[str, Any], question: str) -> WebPlan`.

- [ ] **Step 1: Failing tests:**
  - `test_drops_links_not_in_the_question`: raw `pages=["https://a.example/x", "https://made.up/"]`, question contains only the first → `pages == ("https://a.example/x",)`.
  - `test_rates_need_two_currency_codes`: `{"from": "usd", "to": "INR"}` → `("USD", "INR")`; `{"from": "dollars", "to": "INR"}` → None.
  - `test_caps`: 5 wikipedia queries → first 2; weather days 30 → 7; days 0 with a place → 1; blank strings stripped.
  - `test_empty_plan`: all empty → `.empty` True, `.count == 0`.
  - `test_plan_web_sends_schema_and_today`: a fake provider records `chat_json(model, messages, PLAN_SCHEMA, max_output_tokens=300, cancel=…)`; the system message is A22 with today's long date; the user message is the question; returns `checked(...)` of its JSON.
  - `test_unparsable_plan_is_empty` (content `"nope"`) → empty plan, no raise.
- [ ] **Step 2: Run** `uv run python -m pytest tests/unit/web/test_plan.py -q` → FAIL.
- [ ] **Step 3: Implement.** Schema fields `wikipedia` (array of string, maxItems 2), `news` (string), `weather` (object `place` string, `days` integer), `rates` (object `from`, `to` strings), `pages` (array of string, maxItems 3); all required. A22 (`<!-- version: a22-v1 -->`, loaded with `load_part("a22_web_plan")`): the rules in spec §5, one line per tool saying when to use it, "Today is {today}."
- [ ] **Step 4: Run** → PASS; checks → all PASS.
- [ ] **Step 5: Commit** `feat(web): plan a lookup with any local model`.

### Task 5: Gathering

**Files:**
- Create: `src/evra/web/gather.py`
- Test: `tests/unit/web/test_gather.py`

**Interfaces:**
- Consumes: `WebPlan`, the source functions (Task 3), `Found`, `WebError`, `Cancel` (`evra.llm.cancel`).
- Produces: `@dataclass(frozen=True) class Source: n: int; tool: Tool; title: str; url: str; site: str; date: str; text: str` with `view() -> dict[str, Any]` (everything but `text`); `@dataclass(frozen=True) class Gathered: sources: tuple[Source, ...]; tried: int; failed: int` with property `all_failed: bool` (`tried > 0 and failed == tried`); `class WebSources(http: WebHttp, *, today: Callable[[], date], budget_s: float = 20.0, workers: int = 3, token_budget: int = 6000)` with `gather(plan: WebPlan, cancel: Cancel) -> Gathered`.

- [ ] **Step 1: Failing tests** (fake source functions injected via a `looks: Mapping[Tool, Callable[..., list[Found]]]` keyword, defaulting to the real modules):
  - `test_numbers_sources_in_plan_order`: wikipedia then news then weather then rates then pages; `n` from 1; duplicates by URL dropped.
  - `test_one_failure_keeps_the_rest`: news raises `WebError("offline")` → `failed == 1`, others present.
  - `test_all_failed`: every lookup raises → `all_failed` True, no sources.
  - `test_trims_to_the_token_budget`: three sources of 4,000 words each with `token_budget=6000` → total characters of kept texts ≤ 24,000; the first source keeps more than the last.
  - `test_stop_ends_gathering`: a lookup that waits on an event; `cancel.set("stopped")` → `gather` raises `LlmCancelled` within 1 s.
  - `test_budget_seconds`: a lookup sleeping past `budget_s=0.2` counts as failed (`"timeout"`), gather returns.
- [ ] **Step 2: Run** `uv run python -m pytest tests/unit/web/test_gather.py -q` → FAIL.
- [ ] **Step 3: Implement** with a `ThreadPoolExecutor(max_workers=workers)`, polling futures every 0.1 s for `cancel`, the deadline from `time.monotonic()`. Log `web_gathered` with `tools=[...]`, `tried`, `failed`, `sources`, `seconds` only.
- [ ] **Step 4: Run** → PASS; checks → all PASS.
- [ ] **Step 5: Commit** `feat(web): gather the plan's sources within time and token budgets`.

### Task 6: General answers from sources

**Files:**
- Create: `src/evra/llm/prompts/a23_general_web.md`
- Modify: `src/evra/assistant/compose.py` (`general_web_system`), `src/evra/assistant/general.py` (`answer_general` takes `sources`), `src/evra/assistant/reply.py` (`Stage` + `"searching"`, `Deps.web`, `_general`), `src/evra/assistant/views.py` (`sources`), `src/evra/services/assistant_reply.py` (`Env.web`, `Deps(web=…)`), `src/evra/services/assistant.py` (`web` argument, `_env`), `src/evra/app.py` (wiring), `src/evra/constants.py`
- Test: `tests/unit/assistant/test_general.py`, `tests/unit/assistant/test_reply.py` (General cases), `tests/unit/services/test_views.py`, `tests/unit/services/test_assistant_service.py`, `tests/unit/test_app.py`

**Interfaces:**
- Consumes: `plan_web`, `WebPlan` (Task 4); `WebSources`, `Gathered`, `Source` (Task 5).
- Produces: `Stage` gains `"searching"`; `Deps.web: WebSources | None = None`; `Env.web: Callable[[], WebSources | None]`; `AssistantService(..., web: Callable[[], WebSources | None] = lambda: None)`; `answer_general(..., sources: Sequence[Source] = ())`; `general_web_system(*, today: date, summary: str = "") -> str`; the stored answer's `answer["sources"] = [Source.view(), …]`; view key `sources: list[dict]` (default `[]`); `reason == "web_failed"` when `gathered.all_failed`.

- [ ] **Step 1: Failing tests:**
  - test_general: `test_sources_go_in_as_numbered_data` — with two `Source`s, the last user message contains `<source n="1" title="Okapi" site="en.wikipedia.org">` and the text, after the question line, each through `as_data` (a `<b>` in a source text arrives escaped); the system is `general_web_system`'s.
  - test_reply (General, fake provider and fake `WebSources`): `test_web_off_answers_as_before` (`Deps.web=None` → no `chat_json` call, stages `["writing"]`); `test_empty_plan_answers_without_lookup` (stages `["planning", "writing"]`, no gather); `test_plan_then_lookup_then_answer` (stages `["planning", "searching", "writing"]`, `searching` count = `plan.count`; stored `answer["sources"]` lists `n,tool,title,url,site,date`); `test_all_sources_failed_answers_with_web_failed` (reason `web_failed`, no sources, the answer call still made, with A16's system); `test_stop_during_lookup` (cancel set while gathering → state `stopped`, no `chat_stream` call); `test_my_meetings_never_looks_up` (mode `meetings` with `Deps.web` set → fake `WebSources.gather` never called).
  - test_views: a message whose `answer` has `sources` → view `sources` equal; none → `[]`.
  - test_assistant_service / test_app: the service passes `web()` into `Deps` per reply; `build_app` gives a `WebSources` only while `settings.web_answers` is True (`lambda: web if service.settings.web_answers else None`).
- [ ] **Step 2: Run** `uv run python -m pytest tests/unit/assistant tests/unit/services tests/unit/test_app.py -q` → the new tests FAIL.
- [ ] **Step 3: Implement.** In `_general`, when `self.deps.web` is set: `on_stage("planning", None)`, `plan_web(...)` (append its `ChatResult` cost to the outcome's token counts), if not empty `on_stage("searching", plan.count)` then `gathered = web.gather(plan, cancel)`; answer with `general_web_system` when there are sources, else A16's `general_system`. A23 (`<!-- version: a23-v1 -->`): A16's rules with "You have no internet" replaced by spec §6's rules; placeholders `{name}`, `{today}`, `{instructions}`, `{summary}` as A16. Update `general.py`'s docstring (it now may read the web through its caller).
- [ ] **Step 4: Run** → PASS; checks → all PASS.
- [ ] **Step 5: Commit** `feat(assistant): General answers from web sources when Web answers is on`.

### Task 7: Sources in the window

**Files:**
- Modify: `src/evra/bridge/api.py` (`open_link`), `frontend/src/bridge.ts` (`Stage`, `ChatMessage.sources`, `WebSource`, `open_link`), `frontend/src/strings.ts`, `frontend/src/components/AnswerRows.tsx` (`General`), `frontend/src/components/AssistantView.tsx` (empty-state line), `frontend/src/test/fakeApi.ts`
- Test: `tests/unit/test_bridge.py`, `frontend/src/components/AnswerRows.test.tsx`, `frontend/src/components/AssistantView.test.tsx`, `frontend/src/strings.test.ts`

**Interfaces:**
- Consumes: view key `sources`, reason `web_failed`, stage `searching` (Task 6); `SettingsInfo.web_answers` (Task 1).
- Produces: bridge `open_link(url: str) -> {"ok": bool}` (only `http://`/`https://` with a host, no spaces or control characters; opens with an injected `open_url: Callable[[str], None] = os.startfile`); TS `interface WebSource {n: number; tool: string; title: string; url: string; site: string; date: string}`.

- [ ] **Step 1: Failing tests:**
  - test_bridge: `test_open_link_opens_only_web_links` — `https://en.wikipedia.org/wiki/Okapi` opened; `file:///C:/Windows`, `javascript:alert(1)`, `ms-settings:`, `https://` (no host), `"https://a.b/ x"` → `{"ok": False}`, nothing opened. API surface gains `open_link`.
  - AnswerRows: `"lists an answer's sources and opens one"` — a General answer with two sources shows the heading `strings.sources` ("Sources"), items "1. Okapi — en.wikipedia.org" and "2. Weather for Chennai, India — open-meteo.com"; clicking the first calls `open_link("https://en.wikipedia.org/wiki/Okapi")`. `"says when the web could not be reached"` — reason `web_failed` shows `strings.webFailed`.
  - AnswerRows live: stage `searching` with count 3 shows "Looking up 3 sources".
  - AssistantView: General empty state with `web_answers: false` shows `strings.webAnswersOffHint`; with true it doesn't.
  - strings.test: `assistantStage("searching", 1)` → "Looking up 1 source", `(…, null)` → "Looking it up".
- [ ] **Step 2: Run** `npm --prefix frontend run test` and `uv run python -m pytest tests/unit/test_bridge.py -q` → FAIL.
- [ ] **Step 3: Implement.** Strings, exact: `sources: "Sources"`, `webFailed: "Couldn't reach the web, so this answer is from the model's own knowledge."`, `webAnswersOffHint: "Web answers are off. Turn them on in Settings."`, stage text above; the `claim` line reads "Your meetings stay on this PC" when `web_answers` is true. The Sources list sits after the Markdown, before the action row; each item is a button (title, then " — site", then ", date" when set).
- [ ] **Step 4: Run** → PASS; checks → all PASS.
- [ ] **Step 5: Commit** `feat(ui): an answer's sources, opened in the browser`.

### Task 8: Measure, record, document

**Files:**
- Create: `tools/bakeoff_web.py`
- Modify: `README.md` (Privacy, What works today, Command line), `BUILD.md` (§7.12 General), `DECISIONS.md`, `BACKLOG.md`, `PROGRESS.md`, `CLAUDE.md` (Commands), `THIRD_PARTY_LICENSES.md` (via `--write-register`), `docs/superpowers/specs/2026-12-01-assistant-page-design.md` (C11a note)
- Test: `tests/unit/test_bakeoff_web.py` (the scorer only)

**Interfaces:**
- Consumes: everything above.

- [ ] **Step 1: Failing test** `test_scores_a_plan` for `score(case: Case, plan: WebPlan) -> bool` in `tools/bakeoff_web.py` (a case lists the tools it needs; a plan is right when its non-empty tools equal them; for no-tool cases, an empty plan).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement** the tool: 24 cases (spec §9), `--models`, `--answers` (also runs the gather and answer, reports seconds to the first word and whether each `[n]` is a listed source), prints a table; no question text in logs.
- [ ] **Step 4: Run** the test → PASS; run `uv run python tools/bakeoff_web.py --models gemma4:12b qwen3.5:9b llama3.1:8b` (needs Ollama and the internet; one model at a time; then `ollama stop` each) and record the table in PROGRESS and DECISIONS.
- [ ] **Step 5: Docs.** DECISIONS entry "General may read the web when the owner turns it on (2026-12-09)" (W2, keyless, the sources and why others were rejected, Open-Meteo's non-commercial free tier, C11a now applies to My meetings only). README Privacy: what leaves the PC when Web answers is on. BACKLOG: a keyed engine (Brave) later; prices/scores not covered. `uv run python tools/license_gate.py --write-register`. Checks → all PASS.
- [ ] **Step 6: Commit** `docs: web answers recorded, measured and explained`; `git push -u origin web-search`.
