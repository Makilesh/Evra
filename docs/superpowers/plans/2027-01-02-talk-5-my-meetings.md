# Talk part 5: My meetings

**Goal:** a talk can be in My meetings. Evra says "Let me look.", looks the question up as a typed one is, and says only what was found.
**Spec:** `docs/superpowers/specs/2026-12-29-talk-design.md` §6.2 (My meetings), §6.3, §10 (targets).
**How:** the partner (A27) asks for a lookup by replying `[look]` and the question in full, as `[web]` asks for a search. `run_reply` answers that question unchanged; `talk/look.py` puts the outcome into spoken words, by A28 for checked points and by code for everything else.

## Constraints
- A talk in My meetings never uses the web.
- Names and numbers that Evra says are in the checked points, or the points are spoken instead.
- A question that names a known person or uses a meeting word is always looked up.
- A reply made with no lookup is stored as a General one: it is never evidence.
- Logs carry counts and codes, never words.

## Review focus
- The switch moved while Evra looks; Esc, Record or End during a lookup.
- A meeting deleted after its points were spoken; a cut answer's words and points.
- The web guard: what a talk said from a meeting, then General with Web answers on.
- A model that writes `[look]` with no question, late, or twice.
- No meetings at all; Ollama gone in the middle.

## Tasks
- [x] 1. The marker with a question after it; A27's line and notes for My meetings.
- [x] 2. The lookup and its spoken words (`talk/look.py`, A28), and what is stored.
- [x] 3. The switch in a talk, and where a talk starts.
- [x] 4. The strip, the switch, and a spoken answer with its points in the thread.
- [x] 5. Measured; reviewed by a fresh reader; records.
