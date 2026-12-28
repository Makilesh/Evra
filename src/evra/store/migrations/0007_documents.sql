-- 0007_documents: documents the owner adds (PDF, DOCX, PPTX, TXT, MD) and the passages cut from them.
-- document.state is waiting | reading | ready | failed; reason holds a refusal/failure code; pages
-- counts the pages found, skipped_pages those with no readable text; embed_model names the model whose
-- vectors the passages carry. chunk.vector is float32 little-endian, unit length. chunk_fts is an
-- external-content FTS5 index over chunk.text kept in step by triggers.
-- chunk has an explicit integer key n (not the implicit rowid) because VACUUM may renumber a rowid that
-- is not an INTEGER PRIMARY KEY, which would silently desync the external-content index.
-- Source: spec §4.5; keep BUILD.md §8.2 in sync.
CREATE TABLE document (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    ext TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    bytes INTEGER NOT NULL,
    pages INTEGER NOT NULL DEFAULT 0,
    skipped_pages INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'waiting',
    reason TEXT,
    added_at INTEGER NOT NULL,
    read_at INTEGER,
    embed_model TEXT
);
CREATE INDEX document_sha ON document(sha256);
CREATE INDEX document_state ON document(state, added_at);

CREATE TABLE chunk (
    n INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    document_id TEXT NOT NULL REFERENCES document(id) ON DELETE CASCADE,
    ordinal INTEGER NOT NULL,
    page INTEGER,
    heading TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL,
    vector BLOB,
    embed_model TEXT
);
CREATE INDEX chunk_document ON chunk(document_id, ordinal);

CREATE VIRTUAL TABLE chunk_fts USING fts5(
    text,
    content='chunk',
    content_rowid='n',
    tokenize='porter unicode61 remove_diacritics 1'
);

CREATE TRIGGER chunk_fts_insert AFTER INSERT ON chunk BEGIN
    INSERT INTO chunk_fts(rowid, text) VALUES (new.n, new.text);
END;
CREATE TRIGGER chunk_fts_delete AFTER DELETE ON chunk BEGIN
    INSERT INTO chunk_fts(chunk_fts, rowid, text) VALUES ('delete', old.n, old.text);
END;
CREATE TRIGGER chunk_fts_update AFTER UPDATE OF text ON chunk BEGIN
    INSERT INTO chunk_fts(chunk_fts, rowid, text) VALUES ('delete', old.n, old.text);
    INSERT INTO chunk_fts(rowid, text) VALUES (new.n, new.text);
END;
