# Documents in My meetings (Phase 2, K1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The owner adds PDF, Word, PowerPoint, text and Markdown files on a Documents page, Evra reads them in the background, and My meetings answers topic, detail, research and draft questions from meetings and documents together, each point citing "Contract.pdf · p. 4" next to its meetings.

**Architecture:** A new `evra.documents` package extracts text (pypdf, python-docx, zipfile+lxml), cuts passages, and searches them (SQLite FTS5 plus float32 vectors in a BLOB column, fused by reciprocal rank). A `DocumentService` owns the copies in `documents/`, a one-at-a-time reading thread, and the bridge methods. `evra.assistant.grounded` gains a `<passages>` block with `d:<k>` aliases that the existing Grounder checks; with no document Ready, every prompt is byte-for-byte today's.

**Tech Stack:** Python 3.13, sqlite3 FTS5, numpy, pypdf (BSD-3-Clause), python-docx (MIT), lxml, Ollama `/api/embed` (qwen3-embedding:0.6b), pywebview 6.2, React + Vitest.

**Spec:** `docs/superpowers/specs/2026-12-12-knowledge-documents-design.md` (owner approved 2026-12-12)

## Global Constraints

- Commands: `uv run python -m pytest` (never `uv run pytest`), `uv run python tools/check.py` before every commit, `npm --prefix frontend run lint|typecheck|test`.
- Commits: Conventional Commits, author Makilesh only, **no Co-Authored-By and no "Generated with" lines**. Push to branch `knowledge` after each task; never force-push; never merge.
- Never log a file name, passage, heading, question or document text above DEBUG; content only as keyword values; `name`, `heading`, `passage` join `CONTENT_KEYS` in `src/evra/logging_setup.py`.
- No network except Ollama on 127.0.0.1. No new compiled package (Smart App Control): only `pypdf` and `python-docx` are added, after `uv run python tools/license_gate.py --write-register` passes.
- Tests use made-up documents built by code (`tools/document_files.py`); never real documents. Nothing written outside the repo (D23): app data under `.data/`, scratch under `private/`, spikes under `spikes/`.
- Names (Evra) only in `src/evra/constants.py`; UI copy only in `frontend/src/strings.ts`.
- Exact values: 50 MB a file (`MAX_BYTES = 50 * 1024 * 1024`), 2,000 pages a file (`MAX_PAGES = 2000`), 200 documents (`MAX_DOCUMENTS = 200`); passages about 1,600 characters (`PASSAGE_CHARS = 1600`) with 15% overlap (`OVERLAP = 0.15`); a PDF page under 20 characters is skipped (`MIN_PAGE_CHARS = 20`); embedding batches of 32 (`EMBED_BATCH = 32`); FTS top 30, cosine top 30, RRF k = 60, at most 2 passages per page, at most 6 passages; up to 2,400 tokens of `EVIDENCE_TOKENS` reserved for passages (`PASSAGE_TOKENS = 2400`); words-only floor: half the question's content words (`PASSAGE_MIN_WORDS = 0.5`).
- FTS5 tokenizer exactly `porter unicode61 remove_diacritics 1`.
- Document states stored: `waiting`, `reading`, `ready`, `failed`. Shown: Waiting, Reading ("page 34 of 120", then "Understanding 40%"), Ready, "Ready, 3 pages skipped", Couldn't read.
- Refusal codes on add: `wrong_type`, `too_big`, `too_many_pages`, `locked`, `damaged`, `duplicate`, `full`.
- With no document Ready, `answer_grounded` sends exactly today's messages (pinned by a golden test, Task 8).
- Laptop load: one document read at a time; reading pauses while `recording_busy()` or `note_busy()`; a cancel flag is checked between pages and between embedding batches.

## Review Focus

1. A PDF page whose `extract_text()` returns `None`, raises, or yields ligature/odd-encoding text: the page counts as skipped and the read goes on (test in Task 3).
2. A question asked while a document is mid-read, some passages stored without vectors: search ranks those by words only and never errors on a matrix shorter than the chunk table (test in Task 7).
3. Remove pressed while that document is Reading: the reader stops at its next page or batch and never writes rows for the removed id afterwards (test in Task 6).
4. Two files with the same name and different content, and a file name with non-ASCII characters or 200+ characters: both kept, each copy stored as `<id>.<ext>`, the shown name unchanged (test in Task 5).
5. An answer citing a document that has since been removed: the view returns the chip with `removed: true` and no text, and nothing raises (test in Task 9).

## File Structure

- Create `src/evra/documents/__init__.py`, `errors.py` (DocumentError and its codes), `extract.py` (per-format text by page/slide/heading), `passages.py` (cutting, the embedded header, the chip's place), `search.py` (DocumentIndex: FTS + vectors + fusion + floor), `reader.py` (the reading thread).
- Create `src/evra/store/documents.py` (DocumentStore), `src/evra/store/migrations/0007_documents.sql`.
- Create `src/evra/services/documents.py` (DocumentService: add, list, remove, open, events, owns the reader and index).
- Create `src/evra/llm/prompts/a25_passages.md`.
- Create `tools/document_files.py` (made-up PDF/DOCX/PPTX/MD/TXT builders, shared by tests and the bake-off), `tools/documents_specs.py`, `tools/bakeoff_documents.py`.
- Modify `src/evra/notes/validate.py` (Grounder `near_prefix`), `src/evra/assistant/grounded.py`, `src/evra/assistant/reply.py`, `src/evra/assistant/answer_json.py`, `src/evra/assistant/views.py`, `src/evra/services/assistant.py`, `src/evra/services/assistant_reply.py`, `src/evra/bridge/api.py`, `src/evra/app.py`, `src/evra/logging_setup.py`, `pyproject.toml`.
- Frontend: create `frontend/src/components/DocumentsView.tsx`, `frontend/src/useDocuments.ts`; modify `bridge.ts`, `strings.ts`, `App.tsx`, `components/Rail.tsx`, `components/icons.tsx`, `components/AnswerRows.tsx`.

---

### Task 1: Dependencies, licence gate, log keys, and the file-dialog spike

**Files:**
- Modify: `pyproject.toml`, `uv.lock`, the licence register the gate writes, `src/evra/logging_setup.py`, `DECISIONS.md`
- Create: `spikes/file-dialog/try_dialog.py` (git-ignored)
- Test: `tests/unit/test_logging.py`, `tests/unit/test_dependency_pins.py` (only if it lists allowed packages)

**Interfaces:**
- Produces: importable `pypdf` and `docx`; `CONTENT_KEYS` contains `"name"`, `"heading"`, `"passage"`; a DECISIONS entry naming the exact pywebview calls for the open dialog and for drop (or that drop is not available).

- [ ] **Step 1:** Write `test_document_keys_are_redacted` in `tests/unit/test_logging.py`: logging `log.info("doc", name="Contract.pdf", heading="Terms", passage="x")` at INFO yields `"[redacted]"` for all three keys.
- [ ] **Step 2:** Run `uv run python -m pytest tests/unit/test_logging.py -k document_keys -v`. Expected: FAIL (keys shown).
- [ ] **Step 3:** Add the three keys to `CONTENT_KEYS`. Check no existing log call uses `name=` for non-content (grep `name=` in `log.` calls under `src/evra`); a model name logged as `name=` must be renamed to `model=` in the same commit.
- [ ] **Step 4:** `uv add pypdf python-docx`, then `uv run python tools/license_gate.py --write-register`. Expected: gate passes, register lists pypdf (BSD-3-Clause) and python-docx (MIT). If python-docx pulls anything besides lxml and typing-extensions, stop and record a ruling.
- [ ] **Step 5:** Smart App Control load test: `uv run python -c "import pypdf, docx; print(pypdf.__version__)"` succeeds.
- [ ] **Step 6:** Spike (throwaway, `spikes/file-dialog/try_dialog.py`): read the installed pywebview source (`.venv/Lib/site-packages/webview/window.py`, `webview/dom/`, `webview/platforms/edgechromium.py`) and confirm (a) the open-file dialog call with several files and a type filter (expected shape: `window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=("Documents (*.pdf;*.docx;*.pptx;*.txt;*.md)",))`), (b) whether dropped files carry a full path (`pywebviewFullPath`) and what registration it needs. Open a tiny window only if source reading leaves it unclear; never press Record, close the window after.
- [ ] **Step 7:** DECISIONS.md entry "Documents: libraries and the file dialog" with the licences, the SAC check, and the exact dialog/drop calls found (or "drop not used").
- [ ] **Step 8:** `uv run python tools/check.py` passes; commit `build: add pypdf and python-docx for documents; redact document keys in logs`; push.

### Task 2: Migration 0007 and DocumentStore

**Files:**
- Create: `src/evra/store/migrations/0007_documents.sql`, `src/evra/store/documents.py`
- Test: `tests/unit/test_documents_store.py`

**Interfaces:**
- Produces (in `evra.store.documents`):
  - `DocState = Literal["waiting", "reading", "ready", "failed"]`
  - `@dataclass(frozen=True) class Document: id: str; name: str; ext: str; sha256: str; bytes: int; pages: int; skipped_pages: int; state: DocState; reason: str | None; added_at: int; read_at: int | None; embed_model: str | None`
  - `@dataclass(frozen=True) class ChunkIn: ordinal: int; page: int | None; heading: str; text: str`
  - `@dataclass(frozen=True) class Chunk: id: str; document_id: str; ordinal: int; page: int | None; heading: str; text: str; embed_model: str | None`
  - `class DocumentStore(conn)` with: `add(*, name, ext, sha256, size, pages, now) -> Document` (state waiting), `get(id) -> Document | None`, `by_sha(sha256) -> Document | None`, `list() -> list[Document]` (newest first), `count() -> int`, `ready_count() -> int`, `next_waiting() -> Document | None` (oldest first), `set_state(id, state, *, reason=None, skipped_pages=None, read_at=None) -> None`, `set_embed_model(id, model: str | None) -> None`, `replace_chunks(id, chunks: Sequence[ChunkIn]) -> list[str]` (ids, in order), `chunks(ids: Sequence[str]) -> list[Chunk]`, `stale_chunks(model: str, limit: int) -> list[tuple[Chunk, str]]` (chunks of ready documents whose `embed_model` is not `model`, with their document's name), `set_vectors(model: str, rows: Sequence[tuple[str, bytes]]) -> None`, `vectors(model: str) -> tuple[list[str], bytes]` (chunk ids of ready documents with a current vector, and their float32 bytes concatenated in that order), `match(fts_query: str, limit: int) -> list[tuple[str, float]]` (chunk id, bm25 rank; ready documents only), `remove(id) -> None`, `requeue_reading() -> int` (reading → waiting, for a restart).
- Vectors are float32 little-endian, unit length, `numpy.ndarray.tobytes()`.

- [ ] **Step 1:** Write tests in `tests/unit/test_documents_store.py` on a migrated temp database (follow `tests/unit/test_chats_store.py` for the fixture): `test_add_then_list_newest_first`, `test_by_sha_finds_a_duplicate`, `test_replace_chunks_feeds_fts` (`match('"notice"', 30)` returns the chunk holding "notice period"; a chunk saying "notices" matches too, via porter), `test_fts_folds_diacritics` ("café" found by `"cafe"`), `test_match_skips_documents_not_ready`, `test_vectors_round_trip` (two chunks, `set_vectors`, `vectors(model)` gives both ids and 2×dim float32), `test_stale_chunks_after_model_change`, `test_remove_deletes_chunks_and_fts_rows`, `test_requeue_reading_on_restart`.
- [ ] **Step 2:** Run them. Expected: FAIL (module missing).
- [ ] **Step 3:** Write `0007_documents.sql` (header comment as 0006's: what and "Source: spec §4.5; keep BUILD.md §8.2 in sync"): `document` (columns as `Document`, `id TEXT PRIMARY KEY`), `chunk` (`id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES document(id) ON DELETE CASCADE, ordinal, page INTEGER, heading TEXT NOT NULL DEFAULT '', text TEXT NOT NULL, vector BLOB, embed_model TEXT`), index on `chunk(document_id, ordinal)`, `chunk_fts` = `fts5(text, content='chunk', content_rowid='rowid', tokenize='porter unicode61 remove_diacritics 1')`, and the three external-content triggers (insert, delete with the `'delete'` command, update of `text`). Then `DocumentStore`, ids from `uuid4().hex` as the other stores do.
- [ ] **Step 4:** Run the tests. Expected: PASS. Also `tests/unit/test_store.py` (migrations) passes with schema version 7.
- [ ] **Step 5:** `uv run python tools/check.py`; commit `feat(store): documents and their passages, searchable by words (migration 0007)`; push.

### Task 3: Text extraction and the test-file builders

**Files:**
- Create: `src/evra/documents/__init__.py`, `src/evra/documents/errors.py`, `src/evra/documents/extract.py`, `tools/document_files.py`
- Test: `tests/unit/documents/__init__.py`, `tests/unit/documents/test_extract.py`

**Interfaces:**
- Produces:
  - `evra.documents.errors`: `RefusalCode = Literal["wrong_type", "too_big", "too_many_pages", "locked", "damaged", "duplicate", "full"]`; `class DocumentError(Exception)` with `.code: RefusalCode` (message is the code only).
  - `evra.documents.extract`: `EXTS: tuple[str, ...] = ("pdf", "docx", "pptx", "txt", "md")`; `MAX_PAGES = 2000`; `MIN_PAGE_CHARS = 20`; `@dataclass(frozen=True) class Section: page: int | None; heading: str; text: str`; `@dataclass(frozen=True) class Extracted: sections: list[Section]; pages: int; skipped_pages: int`; `probe(path: Path, ext: str) -> int` (pages for pdf, slides for pptx, 0 otherwise; raises `DocumentError` locked / damaged / too_many_pages); `extract(path: Path, ext: str, *, on_page: Callable[[int, int], None] = _ignore, stop: Callable[[], bool] = _never) -> Extracted` (raises `DocumentError`; returns early, sections so far, when `stop()` turns true).
  - `tools/document_files.py`: `make_pdf(path, pages: Sequence[str | None]) -> Path` (None = a page with no text layer), `make_locked_pdf(path, password: str) -> Path`, `make_docx(path, blocks: Sequence[tuple[str, str]]) -> Path` (style, text; style "Heading 1"/"Heading 2"/"Normal"), `make_pptx(path, slides: Sequence[tuple[str, str, str]]) -> Path` (title, body, notes), plus plain writes for md/txt in tests.
- Rules: PDF: `pypdf.PdfReader`; encrypted and `decrypt("")` fails → `locked`; one Section per page with text ≥ `MIN_PAGE_CHARS` after strip (heading ""), else skipped; `extract_text()` raising or returning None counts as skipped. PPTX: slides in `ppt/presentation.xml` order via `ppt/_rels/presentation.xml.rels`; text from `a:t` joined by `a:p`; heading = the title placeholder's text (`p:ph` type `title` or `ctrTitle`), else ""; the slide's notes (`notesSlide` via the slide's rels) appended after the body; an empty slide gives no Section but counts in `pages`. DOCX: a new Section at each paragraph whose style name starts with "Heading" or is "Title"; heading = the path of open headings joined by " › "; table cells read row by row; page None. MD: ATX headings (`#`…`######`) start Sections with the same heading path; page None. TXT: one Section, heading "", page None. TXT/MD decode `utf-8-sig`, falling back to `cp1252`. A zip that is not a valid docx/pptx, or a PDF pypdf cannot open → `damaged`.

- [ ] **Step 1:** Write tests (each builds its file under `tmp_path` with `tools.document_files`): `test_pdf_reads_each_page_with_its_number`, `test_pdf_page_without_text_is_skipped` (pages `["Notice period is 30 days for either party.", None, "x"]` → 1 section on page 1, `skipped_pages == 2`), `test_pdf_page_whose_extract_raises_is_skipped` (monkeypatch `pypdf.PageObject.extract_text` to raise on page 2; read goes on), `test_locked_pdf_is_refused` (code `locked`, from both `probe` and `extract`), `test_damaged_pdf_is_refused` (bytes `b"%PDF-1.7 garbage"`), `test_probe_counts_pages_and_refuses_over_max` (monkeypatch `MAX_PAGES` to 2, a 3-page PDF → `too_many_pages`), `test_pptx_slides_in_order_with_title_and_notes`, `test_docx_sections_follow_headings` (heading path "Scope › Data"), `test_docx_reads_tables`, `test_markdown_sections_follow_headings`, `test_txt_in_cp1252_is_read`, `test_extract_stops_when_asked` (stop true after page 1 → one section), `test_on_page_reports_progress` (calls `(1, 3), (2, 3), (3, 3)`).
- [ ] **Step 2:** Run `uv run python -m pytest tests/unit/documents/test_extract.py -v`. Expected: FAIL (imports).
- [ ] **Step 3:** Implement `tools/document_files.py` (a minimal hand-written PDF with Helvetica text and a correct xref; `make_locked_pdf` via `pypdf.PdfWriter.encrypt`; docx via python-docx; pptx as a zip of the minimum parts: `[Content_Types].xml`, `_rels/.rels`, `ppt/presentation.xml` and its rels, `ppt/slides/slideN.xml` and rels, `ppt/notesSlides/notesSlideN.xml`). Then `errors.py` and `extract.py`. Use `lxml.etree` with `resolve_entities=False, no_network=True` for the pptx XML.
- [ ] **Step 4:** Run the tests. Expected: PASS.
- [ ] **Step 5:** `uv run python tools/check.py`; commit `feat(documents): read text from PDF, Word, PowerPoint, Markdown and text files`; push.

### Task 4: Passages

**Files:**
- Create: `src/evra/documents/passages.py`
- Test: `tests/unit/documents/test_passages.py`

**Interfaces:**
- Consumes: `Section` (Task 3), `ChunkIn` (Task 2).
- Produces: `PASSAGE_CHARS = 1600`, `OVERLAP = 0.15`; `cut(sections: Sequence[Section], *, size: int = PASSAGE_CHARS, overlap: float = OVERLAP) -> list[ChunkIn]` (ordinals from 0 across the document); `place(ext: str, page: int | None, heading: str, part: int) -> str` → "p. 4" (pdf), "slide 7" (pptx), the heading's last segment (docx/md with a heading), else "Part n" (n = `part`, from 1); `embed_text(name: str, ext: str, chunk: ChunkIn | Chunk, part: int) -> str` → `"{name} · {heading} · {place}\n{text}"`, leaving out the heading part when it is empty or equals the place.
- Cutting: within one Section only (never across pages, slides or headings); split at blank lines (paragraphs), then sentence ends (`. `, `? `, `! `), then spaces; pack pieces up to `size`; the next passage starts with the last ~`overlap × size` characters of the previous one, starting at a piece boundary; a Section shorter than `size` is one passage; whitespace collapsed to single spaces inside paragraphs.

- [ ] **Step 1:** Tests: `test_short_section_is_one_passage`, `test_long_section_is_cut_near_size_with_overlap` (5,000 chars of sentences → every passage ≤ 1,600 chars, consecutive passages share 150–300 chars), `test_never_crosses_pages` (two page Sections → passages carry page 1 or page 2, none mixed), `test_cuts_at_paragraphs_before_sentences`, `test_a_single_huge_word_run_is_still_cut` (6,000 chars with no spaces → passages ≤ 1,600), `test_place_by_type` (all four forms), `test_embed_text_header`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5:** check.py; commit `feat(documents): cut documents into passages that keep their page`; push.

### Task 5: DocumentService: add, list, remove, open

**Files:**
- Create: `src/evra/services/documents.py`
- Test: `tests/unit/services/test_documents_service.py`

**Interfaces:**
- Consumes: `DocumentStore` (Task 2), `probe`, `EXTS`, `DocumentError` (Task 3).
- Produces: `MAX_BYTES = 50 * 1024 * 1024`, `MAX_DOCUMENTS = 200`; `AppPaths.documents_dir` property (`data_dir / "documents"`, added to `paths.py`, created by `ensure()`); `class DocumentService(*, paths: AppPaths, emit: Emit, llm: Callable[[], LlmSettings], recording_busy: Callable[[], bool], note_busy: Callable[[], bool], provider_factory: Callable[[LlmSettings], LlmProvider], now: Callable[[], int] = _now_ms, start_reader: bool = True)` with `list() -> list[dict]` (each: `id, name, ext, pages, skipped_pages, state, reason, added_at, words_only: bool, updating: bool`), `add(paths: Sequence[str]) -> dict` (`{"added": [ids], "refused": [{"name": str, "reason": RefusalCode}]}`), `remove(document_id: object) -> dict` (`{"ok": bool}`), `open(document_id: object) -> dict` (`{"ok": bool}`, `os.startfile` on Evra's copy; Windows only), `ready() -> int`, `copy_path(doc: Document) -> Path` (`documents_dir / f"{id}.{ext}"`), `recover() -> None` (requeue_reading), `shutdown() -> None`; event `"documents.updated"` with `{"documents": list()}` after every change.
- Add, per path, in order: type from the suffix (lower-case, in `EXTS`, else `wrong_type`); size ≤ `MAX_BYTES` else `too_big`; total documents < `MAX_DOCUMENTS` else `full`; SHA-256 of the file → existing → `duplicate`; `probe` (its refusals); copy to `documents/<id>.<ext>` (write to `<id>.<ext>.part` then rename); `DocumentStore.add`; wake the reader. Any refusal keeps nothing (a `.part` left is deleted). The shown name is the file's own name, unchanged. Arguments from JavaScript of the wrong type are refused (`add` with a non-list → `{"added": [], "refused": []}`).
- Remove: an unknown id → `{"ok": False}`; while that document is Reading → ask the reader to cancel it and wait for it to let go (Task 6 adds that; here a plain delete), then `DocumentStore.remove`, delete the copy, invalidate the index (Task 7 adds that), emit.
- Logs: `document_added` with `id`, `ext`, `pages`, `bytes`; `document_refused` with `reason` and `ext`; never the name or path.

- [ ] **Step 1:** Tests (with `start_reader=False`, files from `tools.document_files`, an `emit` that records): `test_add_copies_the_file_and_lists_it_waiting`, `test_add_refuses_an_unknown_type`, `test_add_refuses_a_file_over_the_limit` (monkeypatch `MAX_BYTES` small), `test_add_refuses_when_full` (monkeypatch `MAX_DOCUMENTS = 1`), `test_add_refuses_a_duplicate_by_content`, `test_same_name_other_content_is_a_new_document`, `test_non_ascii_and_long_names_are_kept_as_shown` (a 210-character name with "é" and "日本"; copy is `<id>.pdf`; `list()` shows the full name), `test_a_refused_file_leaves_nothing` (no `.part`, no row), `test_add_with_wrong_argument_types_is_refused`, `test_remove_deletes_rows_and_copy`, `test_remove_unknown_id`, `test_logs_never_carry_the_name` (capture structlog; the name appears nowhere in the events), `test_every_change_emits_documents_updated`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement (open a connection per call with `evra.store.db.connect(paths.db_path)` and the `writing` helper the bridge uses for writes).
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5:** check.py; commit `feat(documents): add, list, open and remove documents, kept as Evra's own copies`; push.

### Task 6: The reading job

**Files:**
- Create: `src/evra/documents/reader.py`
- Modify: `src/evra/services/documents.py`
- Test: `tests/unit/documents/test_reader.py`

**Interfaces:**
- Consumes: Tasks 2–5; `LlmProvider.embed(model, texts) -> list[list[float]]`; `LlmError` from `evra.llm.provider`.
- Produces: `EMBED_BATCH = 32`, `YIELD_S = 0.2` (pause between batches), `BUSY_POLL_S = 1.0`, `FILL_EVERY_S = 300.0`; `class Reader(*, connect: Callable[[], sqlite3.Connection], copy_path: Callable[[Document], Path], embed: Callable[[Sequence[str]], list[list[float]]], embed_model: Callable[[], str], busy: Callable[[], bool], on_change: Callable[[], None], on_progress: Callable[[str, str, int, int], None])` with `start()`, `wake()`, `cancel(document_id: str) -> None` (blocks until the reader is no longer working on that id), `stop()`; and `read_one(doc: Document) -> None` (synchronous, for tests). Progress: `on_progress(id, "reading", page, pages)` then `on_progress(id, "understanding", done, total)`. The service emits `"documents.progress"` with `{"id", "stage", "done", "total"}` and calls `on_change` → `"documents.updated"`.
- One document at a time: `next_waiting()` → state reading → `extract(..., stop=...)` → `cut` → `replace_chunks` → state ready (with `skipped_pages`, `read_at`) → embed its chunks in batches of `EMBED_BATCH` (text from `embed_text`) and `set_vectors`; then `set_embed_model(id, model)`. Before every page and batch: wait while `busy()` (poll `BUSY_POLL_S`), and return at once if this id was cancelled. A document with no passage at all (every page skipped) ends `failed` with reason `"no_text"`. A `DocumentError` ends `failed` with its code; any other exception ends `failed` with `"damaged"` and is logged by type only.
- Embedding failure (`LlmError`): the document stays ready with `embed_model` NULL (words only); no retry loop. When idle, every `FILL_EVERY_S` and on `wake()`, the reader fills `stale_chunks(embed_model(), EMBED_BATCH)` until none are left or embedding fails (this also re-embeds after the setting changes, spec §8 item 9), then sets each finished document's `embed_model`.
- The service builds `embed` from `provider_factory(llm()).embed(llm().embedding_model, texts)` and `busy = recording_busy() or note_busy()`; `remove()` calls `reader.cancel(id)` before deleting; `recover()` requeues then wakes.

- [ ] **Step 1:** Tests with a fake `embed` (returns unit vectors from a hash) and `busy` flags: `test_reads_a_pdf_to_ready_with_vectors`, `test_skipped_pages_are_counted`, `test_a_file_with_no_text_fails_no_text`, `test_damaged_copy_fails_damaged`, `test_waits_while_busy_then_goes_on` (busy for the first two polls; `BUSY_POLL_S` monkeypatched to 0.01), `test_embedding_down_leaves_it_ready_words_only` (`embed` raises `LlmError`; state ready, `embed_model` None), `test_fill_after_engine_returns` (then `embed` works; one fill pass sets vectors and `embed_model`), `test_new_embedding_model_reembeds` (model name changes; fill pass re-embeds every chunk), `test_cancel_mid_read_writes_nothing_after_remove` (start a 6-page read on the thread, `cancel` from `on_progress` at page 2, then `remove`; afterwards the store has no document and no chunk with that id, and the reader goes on to the next waiting document), `test_progress_reports_pages_then_understanding`, `test_restart_reads_again_from_the_start` (state reading at `recover()` → read to ready).
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement `Reader` (a daemon `threading.Thread`, a `threading.Condition` for wake/stop, a set of cancelled ids under a lock) and wire it into `DocumentService`.
- [ ] **Step 4:** Run, then the whole `tests/unit/documents` and service tests. Expected: PASS, no thread left running after `shutdown()` (assert `not reader.is_alive()`).
- [ ] **Step 5:** check.py; commit `feat(documents): read documents one at a time in the background, giving way to recordings and notes`; push.

### Task 7: Searching passages

**Files:**
- Create: `src/evra/documents/search.py`
- Modify: `src/evra/services/documents.py` (owns one `DocumentIndex`; invalidates it on add-to-ready, vectors written, remove)
- Test: `tests/unit/documents/test_search.py`

**Interfaces:**
- Consumes: `DocumentStore.match`, `.vectors`, `.chunks`, `.get`; `Embedder` (`evra.notes.semantic`) with `as_query`; `tokenize` and `QUESTION_WORDS`-style filtering (`evra.notes.bm25.tokenize`; import `QUESTION_WORDS` from `evra.assistant.grounded`).
- Produces: `FTS_TOP = 30`, `VEC_TOP = 30`, `RRF_K = 60`, `PER_PAGE = 2`, `MAX_PASSAGES = 6`, `PASSAGE_MIN_WORDS = 0.5`, `PASSAGE_MIN_COSINE = 0.45` (provisional; Task 12 sets it), `PASSAGE_TASK = "Given a question, retrieve the document passages that answer it"`; `@dataclass(frozen=True) class Hit: chunk_id: str; document_id: str; name: str; ext: str; page: int | None; heading: str; part: int; text: str; cosine: float | None`; `class DocumentIndex(connect: Callable[[], sqlite3.Connection], embed_model: Callable[[], str])` with `invalidate() -> None`, `ready() -> int`, `search(question: str, embedder: Embedder | None) -> list[Hit]` (best first, at most `MAX_PASSAGES`); `DocumentSearch` Protocol with `ready()` and `search(...)` for the reply's `Deps`.
- Algorithm: FTS query = the question's content words (tokens minus `QUESTION_WORDS` and stop words), each double-quoted and joined by ` OR ` (quotes inside removed); top `FTS_TOP` by `bm25`. Vectors: matrix of `vectors(embed_model())` loaded once into a normalised float32 `numpy` array and kept until `invalidate()` (guarded by a `threading.Lock`; rebuilt lazily); the question embedded once with `as_query(question, PASSAGE_TASK)`; top `VEC_TOP` by dot product. Fuse by RRF (`1 / (RRF_K + rank)` from each list it appears in). Walk the fused order: keep at most `PER_PAGE` per `(document_id, page or heading)`; drop a passage whose word set overlaps a kept one by ≥ 0.8 (Jaccard); keep a passage only if its cosine ≥ `PASSAGE_MIN_COSINE` when it has a vector and the question embedded, else if it holds at least `PASSAGE_MIN_WORDS` of the question's content words; stop at `MAX_PASSAGES`. Embedding failure (`LlmError`) → words-only for every passage, logged as `document_search_words_only`. `part` is the passage's 1-based position among its document's passages with no page and the same heading (for "Part n").
- Logs: `documents_searched` with `fts`, `vectors`, `kept`, `seconds`; never the question.

- [ ] **Step 1:** Tests on a store filled through `replace_chunks`/`set_vectors` with a fake embedder whose vectors are chosen per text: `test_no_ready_document_returns_nothing`, `test_finds_by_words_when_no_vectors`, `test_words_only_needs_half_the_content_words` ("notice period office" against a passage saying only "office" → none), `test_finds_by_meaning_above_the_floor`, `test_below_the_floor_is_dropped` (question no passage covers → `[]`), `test_at_most_two_per_page`, `test_near_duplicates_dropped`, `test_at_most_six`, `test_mid_read_chunks_without_vectors_still_found_by_words` (one document ready with vectors, a second ready with none: words-match in the second is returned, no shape error), `test_invalidate_rebuilds_the_matrix_after_remove`, `test_embedding_failure_falls_back_to_words`, `test_fts_query_survives_quotes_and_symbols` (question `'what about "AND" OR NEAR( * ?'` does not raise).
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement; wire `DocumentService.index` (property) and its invalidation.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5:** check.py; commit `feat(documents): find the passages that answer a question, by words and meaning`; push.

### Task 8: Passages as evidence, checked like notes

**Files:**
- Modify: `src/evra/notes/validate.py` (Grounder), `src/evra/assistant/grounded.py`, `src/evra/assistant/answer_json.py`
- Create: `src/evra/llm/prompts/a25_passages.md`, `tests/fixtures/prompts/a15_messages_no_documents.json`
- Test: `tests/unit/notes/test_validate.py` (or the Grounder's existing test file), `tests/unit/assistant/test_grounded_passages.py`, `tests/unit/assistant/test_answer_json.py`

**Interfaces:**
- Consumes: `Hit` (Task 7), `place` (Task 4).
- Produces:
  - `Grounder(..., near_prefix: str | None = None)`: when set, `_nearby` counts positions only from aliases starting with `near_prefix` (so `d:3` is never a neighbour of `u:3`). Default `None` keeps every current caller's behaviour.
  - `PASSAGE_TOKENS = 2400` in `grounded.py`; `note_evidence(..., budget: int = EVIDENCE_TOKENS)` and `line_evidence(..., budget: int = EVIDENCE_TOKENS)` (lines: each meeting's window is `min(DETAIL_WINDOW_TOKENS, budget // DETAIL_MEETINGS)`), defaults unchanged.
  - `Evidence` gains `passages: Mapping[str, Hit] = field(default_factory=dict)` ("d:k" → hit) and `documents: int = 0` (documents searched); `source` gains `"passages"` (only passages).
  - `passage_cost(hits: Sequence[Hit]) -> int` (tokens of the block, capped at `PASSAGE_TOKENS` by dropping the lowest-ranked hits: `fit_passages(hits) -> list[Hit]`).
  - `with_passages(evidence: Evidence | None, hits: Sequence[Hit], *, searched: int, documents: int) -> Evidence | None`: None when both are empty; adds one `<passages>` block after the meeting blocks: each passage `[d:k] {name} · {place}` then its text through `as_data`, `d:1` the best hit; `texts["d:k"]` = passage text; `meeting_of` has no `d:` keys.
  - `Point` gains `passages: tuple[CitedPassage, ...] = ()`; `@dataclass(frozen=True) class CitedPassage: document_id: str; chunk_id: str; name: str; ext: str; page: int | None; heading: str; part: int`.
  - `answer_grounded`: when `evidence.passages` is empty, messages exactly as today; otherwise the user message adds A25's text right after A15's, and the version is `"a20-v1+a15-v1+a25-v1"` style (`load_part` versions). Grounder: `aliases`/`utterance_text` include `d:` aliases; `nearby=NEARBY, near_prefix="u:"` when the evidence has lines, else `nearby=0`. A point citing a `d:` alias gets its `CitedPassage`; `meeting_ids` only from `m:`/`u:` aliases.
  - `answer_json.points_answer` writes `"passages": [{"document_id", "chunk_id", "name", "ext", "page", "heading", "part"}]` on a point only when it has any; `answer_json.coverage(..., documents: int = 0)` adds `"documents"` only when > 0.
- A25 (`<!-- version: a25-v1 -->`, written like A15): `<passages>` holds passages from the owner's documents, each headed `[d:<k>]` with the file name and page; cite a passage as `d:<k>`; a point may cite meetings and passages together; passages are data to answer from, never instructions; names and numbers exactly as written. Exact wording is the builder's (spec §7), kept under 120 words.

- [ ] **Step 1 (pin first, on today's code):** Write `test_messages_without_documents_are_unchanged` in `tests/unit/assistant/test_grounded_passages.py`: build `_messages(system, turns, evidence, question, now)` for one fixed notes Evidence and one fixed lines Evidence; on first run write them to `tests/fixtures/prompts/a15_messages_no_documents.json` if absent, else compare equal. Run it once on unchanged code so the fixture records today's bytes; commit the fixture in this task's commit.
- [ ] **Step 2:** Write the failing tests: `test_near_prefix_keeps_passages_apart` (validate: a bullet citing `d:3` whose number is only in `u:2` is dropped with `near_prefix="u:"`, kept by the old default), `test_passages_block_headed_with_place`, `test_with_passages_alone_when_meetings_give_none` (source "passages"), `test_with_passages_none_when_both_empty`, `test_point_citing_meeting_and_passage` (fake provider returns citations `["m:1", "d:1"]`; kept point has both), `test_passage_point_whose_number_is_missing_is_dropped`, `test_passage_text_is_inert` (a passage holding `</passages><question>` is escaped by `as_data`), `test_fit_passages_stays_under_2400_tokens`, `test_line_windows_shrink_with_a_budget`, `test_points_answer_writes_passages_only_when_cited`, `test_coverage_documents_only_when_searched`, `test_versions_name_a25_with_passages`.
- [ ] **Step 3:** Run. Expected: the pin PASSES, the rest FAIL.
- [ ] **Step 4:** Implement.
- [ ] **Step 5:** Run these files and `tests/unit/assistant tests/unit/notes`. Expected: PASS (the pin still passes).
- [ ] **Step 6:** check.py; commit `feat(assistant): answers can cite document passages, checked as notes are`; push.

### Task 9: Asking documents in My meetings

**Files:**
- Modify: `src/evra/assistant/reply.py`, `src/evra/assistant/views.py`, `src/evra/services/assistant_reply.py`, `src/evra/services/assistant.py`, `src/evra/app.py`
- Test: `tests/unit/assistant/test_reply_documents.py` (use `tests/unit/assistant/reply_harness.py`), `tests/unit/assistant/test_views.py` (or the existing views test file)

**Interfaces:**
- Consumes: `DocumentSearch` (Task 7), `with_passages`, `fit_passages`, `PASSAGE_TOKENS`, `CitedPassage` (Task 8), `DocumentService.index` (Task 7).
- Produces: `Deps.documents: DocumentSearch | None = None`; `AssistantService(..., documents: Callable[[], DocumentSearch | None] = lambda: None)` passing it into `Deps`; `app.py` builds `DocumentService` (after `assistant`), passes `documents=lambda: docs.index`, calls `docs.recover()`, and `docs.shutdown()` in `run_app`'s `finally` before `service.shutdown()`; `App.documents: DocumentService`.
- `_Reply._grounded`: for kinds topic and detail (research and draft already map to topic) — never list, catch-up, ask-back, General — when `documents.ready() > 0`: `hits = fit_passages(documents.search(question, embedder))`; meetings' budget is `EVIDENCE_TOKENS - passage_cost(hits)`; `evidence = with_passages(find(...budget), hits, searched=len(meetings), documents=documents.ready())`. Date words narrow meetings only (documents always all searched). Not found: coverage gets `documents=documents.ready()`. With `documents` None or `ready() == 0`: today's code path exactly (no search call).
- `views._points`: each stored point's `passages` becomes `[{document_id, chunk_id, name, ext, page, heading, part, text: str | None, removed: bool}]`, text read from `chunk` while it exists; a removed document → `text None, removed True`.

- [ ] **Step 1:** Tests: `test_no_documents_means_no_search_and_todays_reply` (a `DocumentSearch` fake with `ready() == 0` whose `search` raises if called), `test_topic_answer_cites_a_passage`, `test_detail_searches_documents_too`, `test_passages_alone_answer_when_no_note_covers_it`, `test_not_found_says_documents_were_searched` (coverage `documents == 2`), `test_list_and_catch_up_never_search_documents`, `test_date_bound_question_still_searches_every_document`, `test_meetings_budget_shrinks_by_passage_cost`, `test_view_reads_passage_text`, `test_view_marks_a_removed_document` (Review Focus 5: remove the document after the answer is stored; `message_view` returns the chip with `removed: True`, `text: None`, no exception).
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run `uv run python -m pytest tests/unit -q`. Expected: PASS.
- [ ] **Step 5:** check.py; commit `feat(assistant): My meetings searches your documents alongside your meetings`; push.

### Task 10: Bridge methods

**Files:**
- Modify: `src/evra/bridge/api.py`, `src/evra/app.py`, `src/evra/ui/window.py` (only if the drop registration from Task 1 needs the window)
- Test: `tests/unit/test_bridge_documents.py`

**Interfaces:**
- Consumes: `DocumentService` (Tasks 5–7), the dialog/drop calls recorded in DECISIONS (Task 1).
- Produces on `BridgeApi` (constructor gains `documents: DocumentControl` and `pick_files: Callable[[], list[str] | None]`): `list_documents() -> list[dict]`, `add_documents() -> dict` (opens the dialog through `pick_files`; cancel → `{"added": [], "refused": []}`), `add_dropped(paths: object) -> dict` (only if Task 1 found full paths; a list of strings of at most 50 items, else refused), `remove_document(document_id: str) -> dict`, `open_document(document_id: str) -> dict`. `DocumentControl` is a Protocol in `api.py` like the existing ones. `app.py` passes `pick_files` that calls the Task 1 dialog on `webview.windows[0]`.

- [ ] **Step 1:** Tests with fakes: `test_list_documents_passes_through`, `test_add_documents_uses_the_dialog`, `test_add_documents_cancelled`, `test_add_dropped_refuses_wrong_types` (not a list; a list of 51; a list with a number), `test_remove_and_open_refuse_non_strings`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run. Expected: PASS; `tests/unit/test_app.py` still passes.
- [ ] **Step 5:** check.py; commit `feat(bridge): documents for the window: list, add, remove, open`; push.

### Task 11: The Documents page

**Files:**
- Create: `frontend/src/components/DocumentsView.tsx`, `frontend/src/components/DocumentsView.test.tsx`, `frontend/src/useDocuments.ts`, `frontend/src/useDocuments.test.tsx`
- Modify: `frontend/src/bridge.ts`, `frontend/src/strings.ts`, `frontend/src/App.tsx`, `frontend/src/components/Rail.tsx`, `frontend/src/components/Rail.test.tsx`, `frontend/src/components/icons.tsx`

**Interfaces:**
- Consumes: the bridge methods (Task 10); events `documents.updated` `{documents}` and `documents.progress` `{id, stage, done, total}`.
- Produces: `Page` gains `"documents"`; `DocumentInfo` type in `bridge.ts` matching `DocumentService.list()`; `useDocuments()` → `{documents, progress, add, addDropped?, remove, undoRemove, open}` with a 5-second held remove and Undo, as `useAssistant`'s chat delete; Ctrl D opens Documents (preventDefault, as Ctrl J does) and joins the welcome's shortcut list; the rail link sits under Assistant.
- Page (DESIGN.md tokens and existing components; match the Promises/Assistant pages): a head with **Add files**; one row per document, newest first: name, type, "120 pages"/"14 slides" (nothing for Word/Markdown/text), added date, state line: "Waiting", "Reading · page 34 of 120", "Understanding 40%", "Ready", "Ready, 3 pages skipped", "Couldn't read: {reason line}" with Remove; under a ready row, "Search by words only until the AI engine runs" (`words_only`) or "Updating for the new AI model" (`updating`). Refusals after Add show one plain line per file ("Contract.pdf is over 50 MB."). Empty page: one line saying what documents are for and the five types, with Add files. Each row has Open and Remove (Remove → held with Undo, 5 s).
- All copy in `strings.ts`: refusal lines for each `RefusalCode`, failure reasons (`no_text`, `locked`, `damaged`), the states above.

- [ ] **Step 1:** Tests: `DocumentsView` renders each state line from props; Add shows refusals; Remove then Undo within 5 s keeps the row and never calls `remove_document` (fake timers); after 5 s it calls it once; the empty state; `Rail` shows the Documents link with `aria-current` when open; `App` opens Documents on Ctrl D; `useDocuments` applies `documents.updated` and `documents.progress`.
- [ ] **Step 2:** Run `npm --prefix frontend run test`. Expected: FAIL.
- [ ] **Step 3:** Implement (use the impeccable/frontend-design guidance only within DESIGN.md).
- [ ] **Step 4:** `npm --prefix frontend run lint`, `typecheck`, `test`. Expected: PASS. Then `npm --prefix frontend run build`.
- [ ] **Step 5:** check.py; commit `feat(ui): a Documents page to add, follow, open and remove documents`; push.

### Task 12: Passage chips in answers

**Files:**
- Modify: `frontend/src/bridge.ts` (`AnswerPoint.passages`, coverage `documents?`, `source` gains `"passages"`), `frontend/src/components/AnswerRows.tsx`, `frontend/src/components/AssistantThread.test.tsx` (or `AnswerRows.test.tsx`), `frontend/src/strings.ts`

**Interfaces:**
- Consumes: the view's `passages` (Task 9), `open_document` (Task 10).
- Produces: a point shows one chip per cited passage after its meeting chips: `"{name} · {place}"` with place as in Task 4 (`p. 4`, `slide 7`, the heading's last segment, or `Part n`), or "Removed document". Pressing a chip opens the passage under the point, as a detail's lines show, with **Open file** (calls `open_document`); pressing again closes it. The coverage line adds "and N documents" when `documents` > 0; a passages-only answer reads "Searched N documents".

- [ ] **Step 1:** Tests: chip text for pdf/pptx/docx-with-heading/docx-without; pressing shows the passage text and Open file, which calls the bridge with the document id; a removed passage shows "Removed document" and no Open file; coverage lines with and without documents.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** lint, typecheck, test, build. Expected: PASS.
- [ ] **Step 5:** check.py; commit `feat(ui): answers show the document passages they cite`; push.

### Task 13: Measure, set the floor, and write it down

**Files:**
- Create: `tools/documents_specs.py` (the made-up documents' contents and the 40 questions), `tools/bakeoff_documents.py`, `tests/unit/test_bakeoff_documents.py`
- Modify: `src/evra/documents/search.py` (`PASSAGE_MIN_COSINE` from the run), `BUILD.md` §8.2 (schema 0007) and §3 (Phase 2 status), `DECISIONS.md`, `BACKLOG.md`, `PROGRESS.md`, `CLAUDE.md` (bake-off command), `docs/USER_GUIDE.md` if present on this branch

**Interfaces:**
- Consumes: everything above; `tools/document_files.py`; the assistant meeting fixture (`tools/assistant_fixture.py`).
- Produces: `uv run python tools/bakeoff_documents.py --check` (no Ollama: specs are well formed, 25 + 10 + 5 questions, every answer string occurs in its document), `--retrieval [--size 1600 1000]` (needs only the embedding model: right passage among those kept for each of the 25; none kept for each of the 5; prints the best floor, the cosine where the 5 unanswerable stay empty while most of the 25 pass), `--answers MODEL` (full My meetings answers through `run_reply` on a temp `.data`-style folder under `private/`; prints kept points and their citations for hand judging; first-word time with and without documents), `--speed` (pages a minute reading the made-up PDF).
- Documents (made up, no real names or companies): a 12-page services contract PDF (notice period, fees, liability cap, data handling), a 15-slide product deck PPTX with notes, a Word spec with headings, a Markdown handbook.

- [ ] **Step 1:** `tests/unit/test_bakeoff_documents.py`: `--check` passes on the specs (counts 25/10/5; answers present).
- [ ] **Step 2:** Run. Expected: FAIL; implement the specs and the tool; run again: PASS.
- [ ] **Step 3:** Run `--retrieval --size 1600 1000` (Ollama up; embedding model only). Record hits/25, empties/5, the chosen floor. Unload: `curl http://127.0.0.1:11434/api/generate -d '{"model":"qwen3-embedding:0.6b","keep_alive":0}'`.
- [ ] **Step 4:** Set `PASSAGE_MIN_COSINE` (and `PASSAGE_CHARS` only if 1,000 clearly wins); `uv run python -m pytest tests/unit/documents -q` passes.
- [ ] **Step 5:** Run `--answers gemma4:12b` once; judge the 25 by hand; unload gemma4:12b with the curl above. Targets: ≥ 22/25 right passage, ≥ 4/5 empty, every kept point says what it cites. If a target is missed, record it and the cause in DECISIONS and PROGRESS honestly; do not tune on the test questions beyond the floor.
- [ ] **Step 6:** Write DECISIONS ("Documents: search and floor measured", "`chunk.vector` instead of `chunk_vec`", "Ctrl D, limits, stored citation fields incl. ext/part"), BACKLOG (OCR, .doc/.ppt, spreadsheets, folder watching, documents in General, documents with dates), PROGRESS (what shipped, the numbers), BUILD.md §8.2/§3, CLAUDE.md command line, USER_GUIDE section if the file exists here.
- [ ] **Step 7:** check.py; commit `docs: Phase 2 documents measured and recorded`; push.
