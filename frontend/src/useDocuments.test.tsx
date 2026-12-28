import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { emit, setApiForTests, type DocumentInfo, type EvraApi } from "@/bridge";
import { DOCUMENT, makeFakeApi } from "@/test/fakeApi";
import { useDocuments } from "@/useDocuments";

afterEach(() => {
  vi.useRealTimers();
  setApiForTests(null);
});

const READING: DocumentInfo = { ...DOCUMENT, id: "d2", name: "Handbook.pdf", state: "reading", pages: 120 };

function mounted(overrides: Partial<EvraApi> = {}) {
  const api = makeFakeApi({ list_documents: vi.fn(async () => [DOCUMENT]), ...overrides });
  setApiForTests(api);
  return { api, result: renderHook(() => useDocuments()).result };
}

it("lists the documents, then follows documents.updated and documents.progress", async () => {
  const { result } = mounted();
  await waitFor(() => expect(result.current.documents).toEqual([DOCUMENT]));
  act(() => emit("documents.updated", { documents: [READING, DOCUMENT] }));
  expect(result.current.documents?.map((d) => d.id)).toEqual(["d2", "d1"]);
  act(() => emit("documents.progress", { id: "d2", stage: "reading", done: 34, total: 120 }));
  expect(result.current.progress.d2).toEqual({ stage: "reading", done: 34, total: 120 });
  // read through: its progress is dropped
  act(() => emit("documents.updated", { documents: [{ ...READING, state: "ready" }, DOCUMENT] }));
  expect(result.current.progress.d2).toBeUndefined();
});

it("keeps a ready document's understanding through other lists, until it ends", async () => {
  const { result } = mounted();
  await waitFor(() => expect(result.current.documents).toEqual([DOCUMENT]));
  // as the reader sends them: ready (words only so far), then understanding
  const fresh: DocumentInfo = { ...READING, state: "ready", words_only: true };
  act(() => emit("documents.updated", { documents: [fresh, DOCUMENT] }));
  act(() => emit("documents.progress", { id: "d2", stage: "understanding", done: 0, total: 10 }));
  act(() => emit("documents.progress", { id: "d2", stage: "understanding", done: 4, total: 10 }));
  act(() => emit("documents.updated", { documents: [{ ...DOCUMENT, id: "d3" }, fresh, DOCUMENT] })); // another added
  expect(result.current.progress.d2).toEqual({ stage: "understanding", done: 4, total: 10 });
  act(() => emit("documents.progress", { id: "d2", stage: "done", done: 4, total: 10 })); // the engine stopped
  expect(result.current.progress.d2).toBeUndefined();
});

it("keeps an event's list over a listing that answers after it", async () => {
  let answer: (docs: DocumentInfo[]) => void = () => {};
  const { api, result } = mounted({
    list_documents: vi.fn(
      () =>
        new Promise<DocumentInfo[]>((resolve) => {
          answer = resolve;
        }),
    ),
  });
  await waitFor(() => expect(api.list_documents).toHaveBeenCalled());
  act(() => emit("documents.updated", { documents: [READING] }));
  await act(async () => answer([]));
  expect(result.current.documents).toEqual([READING]);
});

it("adds through the file picker and gives back what was refused", async () => {
  const refused = [{ name: "Contract.pdf", reason: "too_big" as const }];
  const { api, result } = mounted({ add_documents: vi.fn(async () => ({ added: [], refused })) });
  await waitFor(() => expect(result.current.documents).not.toBeNull());
  let got: unknown;
  await act(async () => {
    got = await result.current.add();
  });
  expect(api.add_documents).toHaveBeenCalledTimes(1);
  expect(got).toEqual(refused);
});

it("holds a removal five seconds for Undo, then removes it once", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const { api, result } = mounted();
  await waitFor(() => expect(result.current.documents).toEqual([DOCUMENT]));

  act(() => result.current.remove("d1"));
  expect(result.current.removing).toEqual(["d1"]);
  await act(() => vi.advanceTimersByTimeAsync(4_900));
  act(() => result.current.undoRemove("d1"));
  expect(result.current.removing).toEqual([]);
  await act(() => vi.advanceTimersByTimeAsync(5_000));
  expect(api.remove_document).not.toHaveBeenCalled();
  expect(result.current.documents).toEqual([DOCUMENT]);

  act(() => result.current.remove("d1"));
  act(() => result.current.remove("d1")); // a second press holds it once
  await act(() => vi.advanceTimersByTimeAsync(5_000));
  expect(api.remove_document).toHaveBeenCalledTimes(1);
  expect(api.remove_document).toHaveBeenCalledWith("d1");
  expect(result.current.documents).toEqual([]);
  expect(result.current.removing).toEqual([]);
});

it("opens a document's copy and says whether it could", async () => {
  const { api, result } = mounted({ open_document: vi.fn(async () => ({ ok: false })) });
  await waitFor(() => expect(result.current.documents).not.toBeNull());
  let ok: boolean | undefined;
  await act(async () => {
    ok = await result.current.open("d1");
  });
  expect(api.open_document).toHaveBeenCalledWith("d1");
  expect(ok).toBe(false);
});
