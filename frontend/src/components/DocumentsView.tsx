import { type RefObject, useLayoutEffect, useRef, useState } from "react";
import type { DocumentInfo, RefusedFile } from "@/bridge";
import { PlusIcon } from "@/components/icons";
import { dayLabel } from "@/format";
import { cn } from "@/lib/utils";
import { strings } from "@/strings";
import type { Documents, Progress } from "@/useDocuments";

const DISPLAY_TITLE = "font-display text-[clamp(2.25rem,4.6vw,3.75rem)] leading-[0.95] font-extrabold outline-none";
const HEAD_BUTTON =
  "inline-flex min-h-8 shrink-0 items-center gap-1.5 rounded-lg bg-band px-3 py-1.5 text-[13px] leading-5 font-semibold whitespace-nowrap transition-colors hover:bg-band-deep";
/** DESIGN.md's quiet button: muted words, band and ink on hover. */
const QUIET_BUTTON =
  "inline-flex h-8 items-center rounded-lg px-1.5 text-[13px] leading-5 font-semibold text-muted transition-colors hover:bg-band hover:text-ink";
const LINK = "ml-0.5 rounded-sm font-semibold text-ink underline decoration-rule underline-offset-[3px] hover:decoration-2";

interface DocumentsViewProps {
  docs: Documents;
  now?: () => number;
}

// The owner's documents, newest first, on a page on the pad with its own scroller: the display
// title with Add files, then one row a document with its type, size and when it was added, how its
// reading goes, and Open and Remove. Remove holds the row five seconds with Undo, as a chat's
// Delete does. Files the picker gave that couldn't be added are said in a notice, one line each.
export function DocumentsView({ docs, now = Date.now }: DocumentsViewProps) {
  const heading = useRef<HTMLHeadingElement>(null);
  const [refused, setRefused] = useState<RefusedFile[]>([]);
  const { documents } = docs;

  const add = async () => {
    setRefused([]);
    setRefused(await docs.add());
  };

  return (
    <div className="enter h-full overflow-y-auto">
      <div className="measure-pad px-[var(--gutter)] pt-[30px] pb-12">
        <header className="flex flex-wrap items-start justify-between gap-x-8 gap-y-4">
          <h1 ref={heading} tabIndex={-1} className={DISPLAY_TITLE}>
            {strings.documents}
          </h1>
          <button type="button" onClick={() => void add()} className={HEAD_BUTTON}>
            <PlusIcon />
            {strings.addFiles}
          </button>
        </header>
        {/* Mounted before it is filled, so a screen reader reads out what lands in it. */}
        <div role="status">
          {refused.length > 0 && (
            <ul className="measure mt-5 rounded-[10px] bg-band-deep px-4 py-3 break-words">
              {refused.map((file, index) => (
                <li key={`${index}-${file.name}`}>{strings.documentRefused(file.name, file.reason)}</li>
              ))}
            </ul>
          )}
        </div>
        {documents?.length === 0 && <p className="mt-6 max-w-[40rem] text-muted">{strings.documentsEmpty}</p>}
        {documents && documents.length > 0 && (
          <ul className="measure -mx-2.5 mt-5">
            {documents.map((doc) => (
              <DocumentRow
                key={doc.id}
                doc={doc}
                progress={docs.progress[doc.id]}
                held={docs.removing.includes(doc.id)}
                now={now}
                heading={heading}
                onOpen={() => docs.open(doc.id)}
                onRemove={() => docs.remove(doc.id)}
                onUndo={() => docs.undoRemove(doc.id)}
              />
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

/** "Added today", "Added yesterday", "Added Tue 3 Nov". */
function added(epochMs: number, now: number): string {
  const day = dayLabel(epochMs, now);
  return strings.addedOn(day === strings.today || day === strings.yesterday ? day.toLowerCase() : day);
}

/** Ready, and its passages still being understood for search (the reader's last step). */
const understanding = (doc: DocumentInfo, progress: Progress | undefined) =>
  doc.state === "ready" && progress?.stage === "understanding";

/** Where its reading is: waiting, a page of so many, understood so far, ready, or why it failed. */
function stateLine(doc: DocumentInfo, progress: Progress | undefined): string {
  if (understanding(doc, progress) && progress) {
    return strings.documentUnderstanding(progress.total > 0 ? Math.round((progress.done / progress.total) * 100) : 0);
  }
  switch (doc.state) {
    case "waiting":
      return strings.documentWaiting;
    case "reading":
      if (progress?.stage === "reading" && progress.total > 0 && (doc.ext === "pdf" || doc.ext === "pptx")) {
        return strings.documentReadingAt(progress.done, progress.total, doc.ext);
      }
      return strings.documentReading;
    case "ready":
      return doc.skipped_pages > 0 ? strings.documentReadySkipped(doc.skipped_pages, doc.ext) : strings.documentReady;
    case "failed":
      return strings.documentFailed(doc.reason);
  }
}

interface DocumentRowProps {
  doc: DocumentInfo;
  progress: Progress | undefined;
  /** Removed, for its five seconds of Undo. */
  held: boolean;
  now: () => number;
  /** Where the focus goes when the row leaves with it. */
  heading: RefObject<HTMLHeadingElement | null>;
  onOpen: () => Promise<boolean>;
  onRemove: () => void;
  onUndo: () => void;
}

// A document's row: being read, it fills band; failed, band-deep. Remove hands the focus to Undo
// and Undo back to Remove; a row that leaves with the focus in it hands it to the page's title.
function DocumentRow({ doc, progress, held, now, heading, onOpen, onRemove, onUndo }: DocumentRowProps) {
  const row = useRef<HTMLLIElement>(null);
  const remove = useRef<HTMLButtonElement>(null);
  const undo = useRef<HTMLButtonElement>(null);
  const pressed = useRef(false); // Remove or Undo was pressed: the other takes the focus
  const [notOpened, setNotOpened] = useState(false);

  useLayoutEffect(() => {
    if (!pressed.current) return;
    pressed.current = false;
    (held ? undo : remove).current?.focus();
  }, [held]);

  useLayoutEffect(() => {
    const [li, title] = [row.current, heading.current];
    return () => {
      if (li?.contains(document.activeElement)) title?.focus();
    };
  }, [heading]);

  const meta = [strings.documentType(doc.ext), doc.pages > 0 && strings.documentPages(doc.pages, doc.ext), added(doc.added_at, now())]
    .filter(Boolean)
    .join(" · ");
  const under =
    doc.state === "ready" && !understanding(doc, progress) && (doc.words_only ? strings.documentWordsOnly : doc.updating ? strings.documentUpdating : null);

  return (
    <li
      ref={row}
      className={cn(
        "flex items-start gap-4 rounded-lg px-2.5 py-2.5 transition-colors",
        held ? "" : doc.state === "failed" ? "bg-band-deep" : doc.state === "reading" ? "bg-band" : "hover:bg-band focus-within:bg-band",
      )}
    >
      <div className="min-w-0 flex-1">
        <p title={doc.name} className={cn("truncate font-semibold", held && "text-muted")}>
          {doc.name}
        </p>
        <p className="text-[13px] leading-5 text-muted tabular-nums">{meta}</p>
        {held ? (
          <p className="text-[13px] leading-5 text-muted">
            <span className="font-semibold text-ink">{strings.removed}</span>
            {" · "}
            <button
              ref={undo}
              type="button"
              onClick={() => {
                pressed.current = true;
                onUndo();
              }}
              className={LINK}
            >
              {strings.undo}
            </button>
          </p>
        ) : (
          <>
            <p className="text-[13px] leading-5 font-semibold tabular-nums">{stateLine(doc, progress)}</p>
            {under && <p className="text-[13px] leading-5 text-muted">{under}</p>}
            {notOpened && <p className="text-[13px] leading-5 text-muted">{strings.documentNotOpened}</p>}
          </>
        )}
      </div>
      {!held && (
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            aria-label={strings.openDocumentLabel(doc.name)}
            onClick={() => {
              setNotOpened(false);
              void onOpen().then((ok) => setNotOpened(!ok));
            }}
            className={QUIET_BUTTON}
          >
            {strings.openDocument}
          </button>
          <button
            ref={remove}
            type="button"
            aria-label={strings.removeDocumentLabel(doc.name)}
            onClick={() => {
              pressed.current = true;
              onRemove();
            }}
            className={QUIET_BUTTON}
          >
            {strings.removeDocument}
          </button>
        </div>
      )}
    </li>
  );
}
