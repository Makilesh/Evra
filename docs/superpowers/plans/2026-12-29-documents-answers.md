# Documents answers: implementation plan

**Spec:** `docs/superpowers/specs/2026-12-29-documents-answers-design.md` (the authority; read all of it).
**Goal:** a question with a meeting half and a document half is answered from both; the planner
knows the documents; a near miss is "not found".
**Files:** `src/evra/assistant/{grounded,reply,plan}.py`, `src/evra/documents/search.py`,
`src/evra/store/documents.py`, `src/evra/llm/prompts/{a25_passages,a26_documents}.md`, their tests,
`tools/bakeoff_assistant.py`, BUILD.md.

## Global constraints
- Test first: each behaviour has a test that fails before the change, and the report shows it failing.
- With no document Ready, or no passage found, evidence, messages, version strings and answers are
  byte for byte what they are now. The pinned messages test is not edited.
- No threshold in `notes/validate.py` changes; the bar stays 0.85 / 0.5.
- Never log a question, a note, a line, a passage, a title, a name or a file name above DEBUG.
- `EVIDENCE_TOKENS` (10,000) is never passed by the whole evidence, `PASSAGE_TOKENS` stays 2,400.
- Conventional Commits, the owner the only author, no trailers. LF line endings.
- No model, no Ollama, no microphone, nothing in `D:\GEN AI\Evra\.data`. `tools/check.py` passes
  before every commit.

## Task 1: the check reads a passage's document name (spec 5.1)
`texts[d:k]` is the passage's text alone. `Grounder` takes an optional alias-to-title mapping, empty
for every other caller, and uses it as spec 5.1 says: names, and a spelled-out number inside a
repeated run of the title's words, for a point that cites that passage. Never the overlap, the
other numbers or the vocabulary.
Tests: the real dropped points are kept, "The Tallyfern team plan is 40 dollars a host a month."
citing the slide 10 passage, and "The Payments API version two specification allows for 1,500
requests a second for the whole platform." citing Limits; a name in neither the title nor the text
still drops; a number only in a file name ("Plan 2026.pdf", heading "Section 40") still drops as
`number_not_cited`; a passage's title backs only its own alias; each case in the review of
2026-12-29 (four false points dropped, three true points kept).

## Task 2: the meeting half (spec 5.2)
- `question_parts(question) -> list[str]` in `grounded.py`: pure, tested on the bake-off's shapes
  (c01, c03, c04, c05), a one-part question, "salt and pepper" (not split), parts under three words.
- `part_evidence(conn, meetings, question, embedder, budget, *, wider=None) -> Evidence | None`:
  steps 1 to 5. `wider` is every meeting, or None when the scope must not widen. Lines first within
  `PART_LINES_TOKENS = 2400` and `budget`, then the notes within the rest; if no note fits beside
  the lines, notes win and the lines go.
- `line_evidence` gains what it needs to head a block with a given number and to take its own
  budget; its present callers and output do not change.
- Embed once: score all the parts, and the wider scope, with as few `vectors` calls as is simple.
- `reply.py:_grounded` calls it only when passages were found, the plan is not a detail, and
  `note_evidence` gave None. `Evidence.source` stays "notes"; `searched` counts the meetings of the
  scope that was used.
- A detail with passages found shares `PART_LINES_TOKENS` among the meetings `line_evidence` reads
  (at most `DETAIL_MEETINGS`), never more than the budget left; with no passage found nothing changes.
- `answer_grounded`: nearby is NEARBY whenever the evidence has a `u:` alias, with near_prefix "u:".
Tests: c04 and c05 shapes with a fake embedder; a detail's lines with passages for one, two and
three meetings, and unchanged without; a date or a person scope is never widened; no
passages → no second look (count the embedder's calls); numbering is shared between a meeting's
<notes> and <lines>; a `u:` citation gives its meeting and its line on the point; the whole evidence
fits EVIDENCE_TOKENS with long notes, long lines and full passages; a failed embedding uses the
word bar; the coverage line counts what was searched and read.

## Task 3: the planner knows the documents (spec 5.3)
- `DocumentStore.ready_names()`, newest first; `DocumentSearch.names() -> list[str]` beside
  `ready()` and `search()`.
- `PlanLists.documents: tuple[str, ...] = ()`; `plan_messages` adds the `<documents>` block after
  `<rows>` and A26 after A14 only when it is not empty; version `…+a14-v5+a26-v1` then. Cap: 80
  characters a name, `DOCUMENT_NAMES_TOKENS = 600` for the lines, then "… and N more".
- `reply.py` fills it; a failure to read the names logs its type and plans without them.
- `prompts/a26_documents.md`, version `a26-v1`, exactly:

  > <documents> lists the file names of the owner's own documents, which are searched beside the
  > meetings. A question that one of them could answer, about its product, its agreement or the
  > team's own rules, is not general: pick its kind by rule 1 as if a meeting had said it. A question
  > about the world, or for advice, is still general. A document is not a meeting: put no M-number in
  > "meetings" for a question about a document.

- `tools/bakeoff_assistant.py --plans --documents`: the same cases with the four made-up documents'
  names (from `tools/documents_specs.py`) on the lists.
Tests: byte-identical messages with no document (pin the present message in a fixture before the
change); the order of the blocks; a name holding a newline, a tag or an instruction is one inert
line; 200 names fit the cap and are counted; names are never logged; `names()` raising.

## Task 4: answer what was asked (spec 5.4)
`a25-v2`, the three rules as they are, then exactly:

  > 4. Answer about exactly what the question names. When a passage gives the fact for something
  > else, such as another plan, product or agreement, that is not the answer: leave it out, and set
  > "found" to false when nothing else answers.
  > 5. Write no point that only says something is missing from the evidence.

Tests: the version, both rules present, the word limit in the present test raised only as needed.

## Task 5: BUILD.md
§7.12 (evidence with passages, the planner's documents), Appendix A (A25 v2, A26), in the same
commits as the code they describe.

## Task 6 (controller): measure and record
Spec §6, then DECISIONS.md, PROGRESS.md, BACKLOG.md.
