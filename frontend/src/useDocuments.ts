// The Documents page's state: the documents, newest first, as Python lists them and then as
// `documents.updated` gives them whole; and the progress of the one being read, from
// `documents.progress`: its pages while Reading, then, once Ready, its passages understood for
// search, until a "done" says that is over. A removal is held five seconds with Undo, as a chat's delete is.
import { useCallback, useEffect, useRef, useState } from "react";
import { getApi, onEvent, type DocumentInfo, type DocumentProgress, type RefusedFile } from "@/bridge";

/** A document removed shows so, with Undo, this long before it goes (as a deleted chat does). */
const REMOVE_HOLD_MS = 5_000;

export type Progress = Omit<DocumentProgress, "id">;

/** Progress still worth showing: pages while Reading, understanding while Ready. */
const current = (doc: DocumentInfo | undefined, p: Progress) =>
  doc !== undefined && (doc.state === "reading" || (doc.state === "ready" && p.stage === "understanding"));

export function useDocuments() {
  const [documents, setDocuments] = useState<DocumentInfo[] | null>(null);
  const [progress, setProgress] = useState<Record<string, Progress>>({});
  const [removing, setRemoving] = useState<string[]>([]);
  /** Lists given so far (a listing or an event): a listing that answers after a newer one is dropped. */
  const given = useRef(0);
  /** Documents held for Undo, with the timer that removes each. */
  const holds = useRef(new Map<string, number>());

  /** A whole list: a document gone, failed, or Ready with only its pages' progress keeps none. */
  const show = useCallback((listed: DocumentInfo[]) => {
    given.current++;
    setDocuments(listed);
    setProgress((known) => {
      const byId = new Map(listed.map((d) => [d.id, d]));
      const kept = Object.entries(known).filter(([id, p]) => current(byId.get(id), p));
      return kept.length === Object.keys(known).length ? known : Object.fromEntries(kept);
    });
  }, []);

  const refresh = useCallback(async () => {
    const before = given.current;
    let listed: DocumentInfo[];
    try {
      listed = await (await getApi()).list_documents();
    } catch {
      return; // the list stays as it was; the next change lists them again
    }
    if (given.current === before) show(listed);
  }, [show]);

  /** The file picker; what it gave that was not added, by name ([] when cancelled). */
  const add = useCallback(async (): Promise<RefusedFile[]> => {
    try {
      return (await (await getApi()).add_documents()).refused;
    } catch {
      return [];
    }
  }, []);

  // The hold is over: the document leaves the list, then Python removes it and lists what is left.
  const removeNow = useCallback(
    async (id: string) => {
      holds.current.delete(id);
      setRemoving((ids) => ids.filter((held) => held !== id));
      setDocuments((listed) => listed && listed.filter((d) => d.id !== id));
      let ok = false;
      try {
        ok = (await (await getApi()).remove_document(id)).ok;
      } catch {
        // listed again below
      }
      if (!ok) void refresh();
    },
    [refresh],
  );

  const remove = useCallback(
    (id: string) => {
      if (holds.current.has(id)) return;
      holds.current.set(
        id,
        window.setTimeout(() => void removeNow(id), REMOVE_HOLD_MS),
      );
      setRemoving((ids) => [...ids, id]);
    },
    [removeNow],
  );

  const undoRemove = useCallback((id: string) => {
    const timer = holds.current.get(id);
    if (timer === undefined) return;
    window.clearTimeout(timer);
    holds.current.delete(id);
    setRemoving((ids) => ids.filter((held) => held !== id));
  }, []);

  /** Evra's copy in its program; false when it couldn't be opened. */
  const open = useCallback(async (id: string): Promise<boolean> => {
    try {
      return (await (await getApi()).open_document(id)).ok;
    } catch {
      return false;
    }
  }, []);

  useEffect(() => {
    const timers = holds.current;
    const offs = [
      onEvent("documents.updated", (payload) => show((payload as { documents: DocumentInfo[] }).documents)),
      onEvent("documents.progress", (payload) => {
        const { id, stage, done, total } = payload as DocumentProgress;
        setProgress((known) => {
          if (stage !== "done") return { ...known, [id]: { stage, done, total } };
          if (!(id in known)) return known;
          const { [id]: _over, ...rest } = known;
          return rest;
        });
      }),
    ];
    void refresh();
    return () => {
      offs.forEach((off) => off());
      timers.forEach((timer) => window.clearTimeout(timer));
      timers.clear();
    };
  }, [show, refresh]);

  return {
    /** Null until Python has listed them. */
    documents,
    /** The document being read, by id: its stage and how far it is. */
    progress,
    /** The documents held for Undo, before they are removed. */
    removing,
    add,
    remove,
    undoRemove,
    open,
  };
}

export type Documents = ReturnType<typeof useDocuments>;
