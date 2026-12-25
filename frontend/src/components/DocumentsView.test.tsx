import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { setApiForTests, type DocumentInfo, type EvraApi } from "@/bridge";
import { DocumentsView } from "@/components/DocumentsView";
import { DOCUMENT, TODAY, makeFakeApi } from "@/test/fakeApi";
import { useDocuments, type Documents } from "@/useDocuments";

afterEach(() => {
  vi.useRealTimers();
  setApiForTests(null);
});

const now = () => TODAY.getTime();

function doc(fields: Partial<DocumentInfo> & { id: string; name: string }): DocumentInfo {
  return { ...DOCUMENT, ...fields };
}

/** The page as the hook's value gives it, with nothing held and every action a mock. */
function shown(documents: DocumentInfo[] | null, extra: Partial<Documents> = {}) {
  const docs: Documents = {
    documents,
    progress: {},
    removing: [],
    add: vi.fn(async () => []),
    remove: vi.fn(),
    undoRemove: vi.fn(),
    open: vi.fn(async () => true),
    ...extra,
  };
  render(<DocumentsView docs={docs} now={now} />);
  return docs;
}

/** The page with the real hook over a fake bridge. */
function Page() {
  return <DocumentsView docs={useDocuments()} now={now} />;
}

function mounted(overrides: Partial<EvraApi> = {}) {
  const api = makeFakeApi({ list_documents: vi.fn(async () => [DOCUMENT]), ...overrides });
  setApiForTests(api);
  render(<Page />);
  return api;
}

const row = (name: string) => screen.getByText(name).closest("li") as HTMLElement;

it("shows each document's state, newest first as listed", () => {
  shown(
    [
      doc({ id: "a", name: "Waiting.pdf", state: "waiting", pages: 120 }),
      doc({ id: "b", name: "Paged.pdf", state: "reading", pages: 120 }),
      // read, and being understood: ready, searched by words until then
      doc({ id: "c", name: "Deck.pptx", ext: "pptx", state: "ready", pages: 14, words_only: true }),
      doc({ id: "d", name: "Plan.docx", ext: "docx", state: "ready", pages: 0 }),
      doc({ id: "e", name: "Scan.pdf", state: "ready", pages: 40, skipped_pages: 3, words_only: true }),
      doc({ id: "f", name: "Notes.md", ext: "md", state: "ready", pages: 0, updating: true }),
      doc({ id: "g", name: "Secret.pdf", state: "failed", reason: "locked", pages: 0 }),
      doc({ id: "h", name: "Blank.pdf", state: "failed", reason: "no_text", pages: 2 }),
    ],
    {
      progress: {
        b: { stage: "reading", done: 34, total: 120 },
        c: { stage: "understanding", done: 4, total: 10 },
      },
    },
  );
  const names = screen.getAllByRole("listitem").map((item) => within(item).getAllByText(/\.\w+$/)[0].textContent);
  expect(names).toEqual(["Waiting.pdf", "Paged.pdf", "Deck.pptx", "Plan.docx", "Scan.pdf", "Notes.md", "Secret.pdf", "Blank.pdf"]);

  expect(row("Waiting.pdf")).toHaveTextContent("PDF · 120 pages · Added today");
  expect(row("Waiting.pdf")).toHaveTextContent("Waiting");
  expect(row("Paged.pdf")).toHaveTextContent("Reading · page 34 of 120");
  expect(row("Deck.pptx")).toHaveTextContent("PowerPoint · 14 slides");
  expect(row("Deck.pptx")).toHaveTextContent("Understanding 40%");
  expect(row("Deck.pptx")).not.toHaveTextContent("Ready");
  expect(row("Deck.pptx")).not.toHaveTextContent("Search by words only"); // the engine is reading it
  // Word, Markdown and text files have no pages to count
  expect(row("Plan.docx")).toHaveTextContent("Word · Added today");
  expect(row("Plan.docx")).not.toHaveTextContent(/pages?\b/);
  expect(row("Plan.docx")).toHaveTextContent("Ready");
  expect(row("Scan.pdf")).toHaveTextContent("Ready, 3 pages skipped");
  expect(row("Scan.pdf")).toHaveTextContent("Search by words only until the AI engine runs");
  expect(row("Notes.md")).toHaveTextContent("Markdown · Added today");
  expect(row("Notes.md")).toHaveTextContent("Updating for the new AI model");
  expect(row("Secret.pdf")).toHaveTextContent("Couldn't read: it's protected by a password");
  expect(row("Blank.pdf")).toHaveTextContent("Couldn't read: there's no text in it to read");
  // every row has Open and Remove
  for (const name of ["Waiting.pdf", "Secret.pdf"]) {
    expect(within(row(name)).getByRole("button", { name: `Open ${name}` })).toBeInTheDocument();
    expect(within(row(name)).getByRole("button", { name: `Remove ${name}` })).toBeInTheDocument();
  }
});

it("reads a page that is still reading without its progress, and a document added another day by its date", () => {
  shown([
    doc({ id: "a", name: "Paged.pdf", state: "reading", pages: 120, added_at: new Date(2026, 10, 3, 9, 0).getTime() }),
    doc({ id: "b", name: "Old.txt", ext: "txt", state: "ready", pages: 0, added_at: new Date(2026, 11, 5, 9, 0).getTime() }),
    doc({ id: "c", name: "One.pdf", state: "ready", pages: 1, skipped_pages: 1 }),
  ]);
  expect(row("Paged.pdf")).toHaveTextContent("PDF · 120 pages · Added Tue 3 Nov");
  expect(within(row("Paged.pdf")).getByText("Reading")).toBeInTheDocument(); // no page yet
  expect(row("Old.txt")).toHaveTextContent("Text · Added yesterday");
  expect(row("One.pdf")).toHaveTextContent("PDF · 1 page");
  expect(row("One.pdf")).toHaveTextContent("Ready, 1 page skipped");
});

it("says what documents are for when there are none, with Add files", async () => {
  const docs = shown([]);
  expect(screen.getByRole("heading", { level: 1, name: "Documents" })).toBeInTheDocument();
  expect(
    screen.getByText("Add documents for the Assistant to search alongside your meetings: PDF, Word, PowerPoint, Markdown or text files."),
  ).toBeInTheDocument();
  expect(screen.queryByRole("list")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Add files" }));
  expect(docs.add).toHaveBeenCalledTimes(1);
});

it("shows nothing but the head until the documents are listed", () => {
  shown(null);
  expect(screen.getByRole("button", { name: "Add files" })).toBeInTheDocument();
  expect(screen.queryByText(/Add documents for the Assistant/)).toBeNull();
});

it("says plainly, one line a file, why files were not added; the next Add clears it", async () => {
  const add = vi
    .fn<Documents["add"]>()
    .mockResolvedValueOnce([
      { name: "Contract.pdf", reason: "too_big" },
      { name: "Photo.png", reason: "wrong_type" },
      { name: "Huge.pdf", reason: "too_many_pages" },
      { name: "Locked.pdf", reason: "locked" },
      { name: "Broken.docx", reason: "damaged" },
      { name: "Again.pdf", reason: "duplicate" },
      { name: "More.pdf", reason: "full" },
    ])
    .mockResolvedValueOnce([]);
  shown([DOCUMENT], { add });
  await userEvent.click(screen.getByRole("button", { name: "Add files" }));
  const status = screen.getByRole("status"); // there before it is filled, so it is read out
  await waitFor(() => expect(within(status).getAllByRole("listitem")).toHaveLength(7));
  const lines = within(status).getAllByRole("listitem").map((item) => item.textContent);
  expect(lines).toEqual([
    "Contract.pdf is over 50 MB.",
    "Photo.png isn't a file Evra can read. Add a PDF, Word, PowerPoint, Markdown or text file.",
    "Huge.pdf has more than 2,000 pages.",
    "Locked.pdf is protected by a password.",
    "Broken.docx couldn't be opened. It may be damaged.",
    "Again.pdf is already in your documents.",
    "More.pdf wasn't added: Evra keeps up to 200 documents. Remove one first.",
  ]);
  await userEvent.click(screen.getByRole("button", { name: "Add files" }));
  await waitFor(() => expect(screen.queryByText("Contract.pdf is over 50 MB.")).toBeNull());
});

it("holds a removed document five seconds with Undo, which keeps it and never removes it", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
  const api = mounted();
  await user.click(await screen.findByRole("button", { name: "Remove Pricing.pdf" }));
  expect(row("Pricing.pdf")).toHaveTextContent("Removed · Undo");
  const undo = screen.getByRole("button", { name: "Undo" });
  expect(undo).toHaveFocus();
  await act(() => vi.advanceTimersByTimeAsync(4_900));
  await user.click(undo);
  expect(screen.getByRole("button", { name: "Remove Pricing.pdf" })).toHaveFocus();
  await act(() => vi.advanceTimersByTimeAsync(5_000));
  expect(api.remove_document).not.toHaveBeenCalled();
  expect(row("Pricing.pdf")).toHaveTextContent("Ready");
});

it("removes a document once its five seconds are over", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
  const api = mounted();
  await user.click(await screen.findByRole("button", { name: "Remove Pricing.pdf" }));
  await act(() => vi.advanceTimersByTimeAsync(5_000));
  expect(api.remove_document).toHaveBeenCalledTimes(1);
  expect(api.remove_document).toHaveBeenCalledWith("d1");
  expect(screen.queryByText("Pricing.pdf")).toBeNull();
  expect(screen.getByRole("heading", { level: 1, name: "Documents" })).toHaveFocus(); // the focus was in the row
});

it("opens a document, and says so when it couldn't", async () => {
  const api = mounted({ open_document: vi.fn(async () => ({ ok: false })) });
  await userEvent.click(await screen.findByRole("button", { name: "Open Pricing.pdf" }));
  expect(api.open_document).toHaveBeenCalledWith("d1");
  expect(await within(row("Pricing.pdf")).findByText("Evra couldn't open it. Windows may have no program for this type of file.")).toBeInTheDocument();
});
