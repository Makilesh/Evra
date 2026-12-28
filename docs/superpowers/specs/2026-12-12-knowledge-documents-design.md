# Phase 2, Knowledge: documents the owner adds, asked in My meetings (design)

Status: the owner chose **K1** on 2026-12-12: documents join My meetings, one place to ask, and an
answer can cite a meeting and a document page side by side. They earlier asked for Phase 2 to be
done "properly", on whatever laptop runs it, without overloading it. Everything else here is my
call, marked *(my call)*. BUILD.md §3 lists Phase 2 as "Document/PDF import" (asking across
meetings moved into Phase 1 with the Assistant).

## 1. Why

Evra already answers from the owner's meetings. The material around a meeting (the deck that was
presented, the contract under discussion, the spec, the policy) lives in files on the same PC.
Today the owner has to open those files and search them by hand, and the Assistant can't connect
"what did we agree about the notice period" with what the contract actually says. Phase 3's Evra
Live answers "from past meetings, imported documents, the web and the model" (BUILD.md §1), so
the retrieval built here is the one Live will use.

## 2. Goals, non-goals, anti-goals

Goals
- The owner adds PDF, Word (.docx), PowerPoint (.pptx), text (.txt) and Markdown (.md) files on a
  new **Documents** page, sees each one read, and can remove it.
- A My meetings question about a subject or a fact (the plan's topic, detail, research and draft
  kinds) is answered from meetings **and** documents together. Each point cites what it came from:
  a meeting (as today) or a document passage, shown as "Contract.pdf · p. 4".
- A cited passage can be read under the point, and the file opened from there.
- Works on every setup, with Smart App Control on, offline, on the models the PC already has.

Non-goals (BACKLOG)
- Scanned pages (no text layer) are not read: no OCR. The Documents page says how many pages
  were skipped.
- Old formats (.doc, .ppt), spreadsheets, e-mail files, web pages saved as HTML, images.
- Watching folders or syncing a drive. The owner adds files one by one or several at once.
- Documents in General mode. General stays as it is (model, plus the web when switched on).
- Lists (promises, decisions, open questions) from documents: those stay meeting records.
- Attaching a document to one meeting (K3) and a separate My documents mode (K2): not chosen.

Anti-goals
- A document's text leaving the PC, or appearing in a log above DEBUG.
- A document's text acting as an instruction: passages are data, as transcript lines are.
- A point whose names and numbers its cited passage doesn't contain: passages go through the same
  check as a My meetings answer's notes and lines today (names and numbers, no meaning check).
- An import that slows a recording, or a note being written, or that runs the laptop flat out.
- A worse My meetings answer for someone who has added no documents: with no documents, every
  path is exactly today's.

## 3. Approaches considered

What the owner chose (where documents live): **K1** in My meetings (chosen); K2, a third mode,
"My documents" (safer, but a question spanning meetings and documents wouldn't work); K3,
documents attached to a meeting (narrowest, no library).

How to build it (my call; the owner handed over the how):
- **Search: SQLite FTS5 plus meaning vectors stored as BLOBs and compared in numpy (chosen).**
  FTS5 is built into Python's `sqlite3`; the vectors come from the embedding model every setup
  already pulls (`qwen3-embedding:0.6b`, D17) through Ollama's `/api/embed`, as the note job's
  linking does. 20,000 passages are 80 MB of float32 at 1024 dimensions, searched in a few ms.
- `sqlite-vec` (rejected for now): a loadable DLL that Smart App Control may block, pre-1.0, and
  not needed below ~100,000 passages. BUILD.md's planned `chunk_vec` table is replaced by a
  `vector` column on `chunk` (DECISIONS entry).
- Evra's in-memory BM25 (`evra.notes.bm25`, used for notes and lines) over every passage
  (rejected): it re-tokenizes everything per question; FTS5 keeps the index on disk.
- PDF reading: `pypdf` (BSD-3-Clause, pure Python, chosen); `pypdfium2` only if `pypdf` proves too
  weak on the test set (a DLL to load-test first); `pdfminer.six` pulls in `cryptography`;
  PyMuPDF is AGPL (excluded).
- Word: `python-docx` (MIT, pure Python; its one compiled dependency, `lxml`, already loads under
  Smart App Control). PowerPoint: read the .pptx XML with `zipfile` and `lxml` directly, not
  `python-pptx`, which would bring Pillow (a new compiled package) for no text gain. Text and
  Markdown: standard library.

## 4. The design

### 4.1 Adding a document
- The Documents page (a rail item under Assistant, with its own chord, *(my call)* Ctrl D) lists
  documents newest first: name, type, pages (or slides), added date, and state.
- **Add files** opens the Windows file dialog through pywebview (several files at once, filtered to
  the five types). Dropping files on the page also adds them if pywebview hands over their paths;
  the builder confirms both in the installed pywebview before relying on them (spike).
- Evra keeps **its own copy** of each file in the data folder (`documents/<id>.<ext>`), so moving
  or deleting the original never breaks a citation, and "Open" opens Evra's copy. *(my call)*
- Limits *(my call)*: 50 MB a file, 2,000 pages a file, 200 documents. A file over a limit, of
  another type, password-protected, or damaged is refused with one plain line, and nothing is kept.
- Adding the same file again (same SHA-256) says it's already there. A changed file under the same
  name is a new document; the owner removes the old one.

### 4.2 Reading a document
- States: **Waiting**, **Reading** (with "page 34 of 120" then "Understanding 40%"), **Ready**,
  **Ready, 3 pages skipped** (no text on them), **Couldn't read** (with the reason and Remove).
- Steps: extract text by page (PDF), by slide with its notes (PPTX), by heading (DOCX, MD), or as
  one run (TXT); cut into passages; store the passages and their FTS5 rows; embed the passages and
  store each vector; Ready.
- Passages *(my call, to be measured)*: about 1,600 characters, about 15% overlap, cut at headings,
  then paragraphs, then sentences; never across a page or slide boundary, so every passage has one
  page or slide number. Each passage keeps its page or slide, its heading path, and its order. The
  text embedded is "{file name} · {heading} · p. {n}" and a newline before the passage; the text
  shown and checked is the passage alone.
- A page with fewer than 20 characters of text counts as skipped.
- One document is read at a time, in a background job *(my call)*. It pauses while a recording
  loads, runs or stops, and while a note is written (`recording_busy`, `note_busy`, as the
  Assistant waits), and resumes after. Embedding goes in batches of 32 with a short yield between
  batches, so a question asked meanwhile is not starved. Closing Evra mid-read leaves the document
  Waiting; the next start reads it again from the beginning.
- If the embedding model is missing or Ollama is down, the document becomes Ready without vectors
  ("Search by words only until the AI engine runs"), and its vectors are filled the next time the
  engine answers.

### 4.3 Asking
- The plan (A14) does not change. Code decides when documents are searched: for every topic,
  detail, research and draft question, when at least one document is Ready. *(my call: across
  models, code is steadier than asking the plan to name a new lookup.)*
- Search: FTS5 `bm25` top 30 and cosine top 30 over all Ready passages, fused by reciprocal rank
  (k = 60), at most 2 passages from one page, near-duplicates dropped; a passage enters the
  evidence only above a relevance floor set from the bake-off (as TOPIC_MIN_SCORE was), so a
  question no document covers adds nothing. The question is embedded with the model card's query
  instruction; passages without one (as the note linking does).
- Evidence: the meeting evidence (notes or lines, as today) plus up to 6 passages, under a shared
  token budget (today's EVIDENCE_TOKENS) with meetings filled first. Passages are a new block,
  `<passages>`, each headed `d:<k>` with its file name and page, inert as other evidence.
- If meetings give no evidence but passages do, the answer comes from the passages alone. If
  neither does, the answer is today's "not found", which now also says documents were searched.
- The answer prompt (A15) learns `d:<k>` aliases; every point is checked against what it cites by
  the existing Grounder, a passage counting as a note does (no neighbours). A point may cite a
  meeting and a passage together.
- My meetings' date words ("last week") narrow meetings only; documents have no date in this step.

### 4.4 Showing an answer
- A point citing a passage shows a chip "Contract.pdf · p. 4" (slide 7, or the heading for Word and
  Markdown) next to any meeting chips. Pressing it opens the passage under the point, as a
  detail's lines show today, with **Open file**, which hands Evra's copy to Windows (the page can't
  be passed to every PDF reader, so the chip says which page).
- A cited document removed since shows "Removed document", like a meeting removed since.
- "Searched N meetings" lines say "and N documents" when documents were searched.

### 4.5 Data
- Migration 0007: `document` (id, name, ext, sha256, bytes, pages, skipped_pages, state, reason,
  added_at, read_at, embed_model), `chunk` (id, document_id, ordinal, page, heading, text,
  vector BLOB nullable, embed_model), `chunk_fts` (FTS5 over `chunk.text`, external content,
  `porter unicode61 remove_diacritics 1`, kept in step by triggers).
- Removing a document deletes its rows and its copy, after the page's 5-second Undo (as deleting a
  chat). An answer already stored keeps its text; its passage chips show "Removed document".
- The vectors are loaded into one normalised float32 matrix on the first question and kept until a
  document is added or removed; a matrix built with another embedding model than the one set is
  rebuilt by re-embedding in the background.

### 4.6 Privacy and logs
- Nothing in this phase uses the network except Ollama on 127.0.0.1.
- Logs carry document ids, counts, pages, seconds and error codes; never a file name, a passage,
  a heading or a question (`name`, `heading`, `passage` join the redacted keys).

## 5. Constraints
- Licence gate before `pypdf` and `python-docx` (both permissive; the gate must pass, and the
  register gains them).
- Smart App Control: no new compiled package (`pypdf` and `python-docx` are pure Python).
- Never log document content above DEBUG; never open a network listener; data under `.data/` in a
  checkout; tests use made-up documents only (never real ones).
- The laptop: one import at a time, paused during recording and note writing.

## 6. Measuring
A bake-off `tools/bakeoff_documents.py` on made-up documents (a contract PDF, a slide deck, a
Word spec, a Markdown handbook; 40 questions: 25 that a document answers, 10 that a meeting fixture
answers, 5 that nothing answers). Targets on gemma4:12b: the right passage among those given for
at least 22/25; no passage given for at least 4/5 of the unanswerable; every kept point cites
something that says it. Also: reading speed (pages a minute on this PC) and first-word time with
and without documents. Chunk size 1,600 against 1,000 characters is compared there.

## 7. Left to the builder
- The exact pywebview file-dialog and drop calls (spike first).
- Exact UI layout of the Documents page within DESIGN.md's tokens and components.
- How the matrix cache is invalidated across threads.
- Prompt wording for A15's passages and the not-found line, with version bumps.

## 8. Calls settled after the builder check *(all my calls)*
1. **The check:** a passage is checked as an answer's notes are today: every name and number in a
   point must be in what it cites. No meaning check is added (My meetings answers have none). The
   bake-off's "cites something that says it" is judged by hand on the 25 answered questions.
2. **Stored citations:** a point stored in the answer JSON gains `passages`: a list of
   `{document_id, chunk_id, name, page, heading}`. The view reads the passage text from `chunk`
   while it exists; once the document is removed the chip shows "Removed document" and no text.
   The name, page and heading stay in the local database only and are never logged.
3. **Mixed evidence:** `Evidence` carries several blocks, each with its kind (`notes`, `lines`,
   `passages`) and its aliases (`m:`, `u:`, `d:`). The check runs per kind: lines with NEARBY
   neighbours, notes and passages with none. With no document Ready, no passages block is built
   and every call is byte-for-byte today's (a test pins the prompts).
4. **Relevance floor:** a passage needs a cosine of at least a floor (from the bake-off) to the
   question, after fusion has ranked it. In words-only mode (no vectors) it needs FTS5 to match at
   least half of the question's content words, as TOPIC_MIN_WORDS does for notes.
5. **Which questions search documents:** topic, detail, research and draft, which today all go
   through `note_evidence` or `line_evidence` and `answer_grounded`. Lists and catch-up don't. A
   date-bound question still searches every document (documents carry no date in this step).
6. **Budget:** when passages pass the floor, up to 2,400 tokens of EVIDENCE_TOKENS are kept for
   them, and meetings get the rest; unused passage room goes back to meetings.
7. **The reading job:** a new worker thread (not the note job), one document at a time, checking
   `recording_busy`, `note_busy` and a cancel flag between pages and between embedding batches.
   Remove while Reading sets the flag, then deletes. A restart re-reads from the start (a
   2,000-page file is minutes, and rare).
8. **Pages:** `chunk.page` is the PDF page or the PPTX slide, and null for Word, Markdown and text,
   whose chips show the heading (or "Part n" with none). The 20-character skip rule is for PDF
   pages only; an empty slide simply has no passage.
9. **A new embedding model:** after the setting changes, documents are re-embedded in the
   background without asking, with "Updating for the new AI model" on the Documents page. Search
   uses words only for passages without a current vector meanwhile.
