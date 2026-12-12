# General mode: answers from the web, keyless (design)

Status: decided by the owner 2026-12-08 (W2: off until switched on; no keys; "the best result we
can give"); the rest are my calls, marked *(my call)*. Implements spec §8 step 4's S18 early and
reverses C11a for General only (DECISIONS "General may read the web when the owner turns it on").

## 1. Why

The owner wants the Assistant's General mode to work like their own ChatGPT: any question, with
fresh facts, for anyone who installs Evra. Today General answers from the local model's knowledge
alone and says "You have no internet". The model differs by PC (Best `gemma4:12b`, Light
`qwen3.5:4b`, or the owner's own pick), so nothing may depend on one model's quirks.

## 2. Goals, non-goals, anti-goals

Goals
- When **Web answers** is on (Settings), a General question that needs recent or checkable facts
  is answered from web sources, with numbered sources the owner can open.
- Works with no account, no key and no signup, on every setup's model, on a PC with Smart App
  Control on.
- Uses only sources whose providers allow apps to use them.

Non-goals (BACKLOG)
- A general web search engine. None is keyless and allowed: DuckDuckGo's `/html` is disallowed
  in its robots.txt, and the `ddgs` library's compiled part (`primp`) is blocked by Smart App
  Control (spike 2026-12-08); Bing's API closed 2025-08-11; Google's Programmable Search takes no
  new customers; GDELT's news API answered only 429 (spike). A bring-your-own-key engine (Brave)
  can come later, when the owner wants keys.
- Stock, crypto and product prices, live sports scores: no keyless allowed source. The answer
  says so.
- My meetings never reads the web. A meeting's words never go into a web request.

Anti-goals
- Any meeting, note or chat text leaving the PC. Only the plan's search words, a place name,
  currency codes and links the owner typed leave it.
- A request the owner didn't cause: nothing runs while Web answers is off, and nothing runs
  in the background.
- An answer that hides where a fact came from, or a source list with links the model invented.

## 3. Approaches considered

- **A. The model's own tool calls** (Ollama `tools`). Varies by model and template; small models
  misuse them; harder to test. Rejected.
- **B. Evra-driven plan, then answer** *(chosen)*. One `chat_json` call returns a plan in a fixed
  shape; Evra runs it; the answer is streamed from what was found. Ollama's `format` constrains
  decoding, so every model returns a valid plan. Spike `spikes/general_plan.py` (search or not,
  20 questions): gemma4:12b 20/20, qwen3.5:9b 19/20, llama3.1:8b 19/20, under 1 s a plan. Same
  shape as My meetings (plan → read → answer).
- **C. Always search.** Slower for "write a haiku", and sends words out for nothing. Rejected.

## 4. Sources ("tools")

All over HTTPS with the standard library (`urllib`), a `User-Agent` of
`{APP_NAME}/{version} (+{repo url})` (Wikimedia refuses generic agents), no proxies from the
environment *(my call: as the Ollama client)*, 10 s a request, at most 3 requests at a time
(Wikimedia's guidance), and the whole gathering stage within 20 s.

| Tool | Provider (terms) | Request | What the answer gets |
| --- | --- | --- | --- |
| `wikipedia` | Wikipedia, MediaWiki API (allowed with a descriptive User-Agent; 200/min) | `list=search` (3 hits), then `prop=extracts&explaintext` | the top page's plain text up to 1,500 words, the next two pages' intros |
| `news` | Wikipedia "Portal:Current events/YYYY Month D" (same API, `action=parse`) | the last 7 days, newest first | the day's items that share a word with the plan's keywords (up to 15), each with its date |
| `weather` | Open-Meteo (free, no key, CC BY 4.0; free API for non-commercial use) | geocoding (1 place), then daily forecast (up to 7 days) and current conditions | place, country, dates, min/max °C, rain chance, wind, weather code in words |
| `rates` | Frankfurter (ECB reference rates, open source, no key) | `/v1/latest?base=X&symbols=Y` | the rate and its date |
| `page` | the link the owner typed | GET, HTML or plain text only, a longer page is read up to a 2 MB cap, up to 3 redirects | main text up to 1,500 words (`lxml`: drop script/style/nav/header/footer/aside/form; prefer `article`/`main`) |

Tested 2026-12-08 (`spikes/keyless_sources.py`): Wikipedia 0.5–0.9 s a call, Open-Meteo 0.6–0.8 s,
Frankfurter 1.1 s, Current events 0.5 s a day. `lxml` (BSD-3-Clause, already allowed) is the one
new dependency and loads under Smart App Control.

**Safety for `page`** *(my call)*: `http`/`https` only; the host's every resolved address must be
public (no loopback, private, link-local, multicast, reserved, or the Ollama URL); each redirect
is checked again; cookies are not kept; `.pdf` and other non-text types are skipped with a note.

## 5. The plan

`chat_json` with a schema of plain fields (small models fill flat shapes best) *(my call)*:

```json
{"wikipedia": ["≤2 queries"], "news": "keywords or empty", "weather": {"place": "", "days": 0},
 "rates": {"from": "", "to": ""}, "pages": ["≤3 links the owner typed"]}
```

Rules in the plan prompt (A22): use a tool only when the answer needs recent, changing or
checkable facts or a link the owner gave; nothing for explanations, writing, maths, advice or
opinions; queries stand alone (name the subject, the year when it matters). Evra then keeps
`pages` only if each link appears in the owner's question (never a link the model made up),
and keeps a `rates` pair only if both are 3-letter codes.

The plan runs only when Web answers is on and the question is General. With every field empty,
the answer is A16's as today.

## 6. The answer

Sources become numbered blocks in the last user message, each through `as_data`:
`<source n="1" title="…" site="en.wikipedia.org">text</source>`. A new system prompt part
A23 (General with sources) replaces A16's "You have no internet" with: answer from the sources
when they cover the question; put `[n]` after each fact taken from source n; say when sources
disagree or are dated; if they don't cover it, say so and answer from your own knowledge,
marked as possibly out of date; never invent sources, links or numbers. Sampling, streaming,
Stop, Shorter / More detail and the output limit are as A16's. The total sources budget is
6,000 tokens (estimated 4 characters a token), cut by dropping the lowest-ranked text first
*(my call: fits `qwen3.5:4b` and the 32k context with turns)*.

## 7. What the owner sees

- **Settings → Web answers**: a switch, off. Help: "General can look things up on Wikipedia,
  Open-Meteo (weather) and Frankfurter (exchange rates), and read links you paste. Only the
  search words leave this PC, never your meetings." 
- **While answering**: the steps line shows "Planning", then "Looking it up" with a count
  ("Looking up 3 sources"), then "Writing" (new stage `searching`).
- **Under the answer**: "Sources" — a numbered list: title, site, and the date for news and
  rates. Clicking opens it in the default browser (new bridge `open_link`, `https://` and
  `http://` only, through `os.startfile`). Weather shows "Weather data by Open-Meteo.com" as
  its source (CC BY 4.0).
- **When a source fails**: the answer uses the rest. When all fail, a line under the answer:
  "Couldn't reach the web, so this answer is from the model's own knowledge." (reason
  `web_failed`).
- **When web answers is off**: as today. The General empty state adds one line: "Web answers
  are off. Turn them on in Settings."
- The "Everything stays on this PC" line becomes "Your meetings stay on this PC" while web
  answers are on.

## 8. Storage, logs, privacy

- Sources go in the answer's `answer_json["sources"]` as `[{n, title, url, site, date}]`
  (no migration). Page text is not stored. History turns carry the answer's text only.
- Regenerate, Shorter and More detail plan and look up again *(my call: simplest, and
  fresh)*.
- Logs: tool names, counts, seconds, HTTP status classes and error codes. Queries, places,
  links and page text are content: `query`, `url`, `place`, `source` join `CONTENT_KEYS`, and
  nothing else logs them.
- README's privacy section, `BUILD.md` §7.12 and spec C11a are updated; DECISIONS gets the
  entry.

## 9. Measurement and acceptance

- Unit tests with fake HTTP for every tool, the plan's checks, the SSRF guard, budgets, Stop
  between tools, failure lines, the view's sources, the Settings switch and the Sources list.
- `tools/bakeoff_web.py` *(my call)*: 24 questions (16 that need a source across the five
  tools, 8 that need none) on each installed model: plan accuracy, the right tool, a cited
  answer, seconds to first word. Target on gemma4:12b: ≥ 22/24 right plans, first word within
  6 s with web, every `[n]` pointing at a listed source.

## 10. Left to the builder

File layout under `src/evra/web/` (one module per source plus `fetch.py`, `plan.py`, `gather.py`),
the exact prompt wording within the rules above, and test names.
