# Talk part 3: better web search, typed and spoken

**Goal:** Evra writes the web search from the conversation, tries once more when the answer isn't there, and a talk can use the web.
**Spec:** `docs/superpowers/specs/2026-12-29-talk-design.md` §6.2 (General), §10 (targets).
**How:** one shared `Lookup` (`assistant/lookup.py`) plans, guards and gathers for both. The model asks for a search, or a second one, by answering with a marker alone. A talk's rules stay as they are: a looked-up reply is one reply that starts with "Let me look that up."

## Constraints
- My meetings never uses the web. With Web answers off, nothing touches the network.
- The call that writes a search never sees a My meetings answer or a summary. Code drops a search holding a name or number found only in them.
- Two searches at most, 20 s in all. Logs carry counts, never words.
- The 24 questions of `tools/bakeoff_web.py` do no worse; 24 follow-ups: the subject is in the search for at least 22.

## Review focus
- A meeting fact repeated in a General answer, then asked about: blocked.
- Esc, speech, Record or End while it searches.
- The web is down; the second search finds nothing; the marker split over two chunks, or followed by more words.
- A link typed in an earlier message; a made-up link.
- The chat has old General answers without the new fields.

## Tasks
- [x] 1. Follow-up cases in `tools/bakeoff_web.py`, measured on today's A22.
- [x] 2. A22 reads the conversation and writes the question out (`web/plan.py`); the guard (`assistant/lookup.py`).
- [x] 3. Typed: the second try, and the searches shown under the answer.
- [x] 4. Spoken: the marker in A27, "Let me look that up.", "Searching the web" on the strip, sources in the chat.
- [x] 5. Measured; reviewed by a fresh reader; records.
