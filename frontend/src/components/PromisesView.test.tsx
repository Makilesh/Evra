import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import App from "@/App";
import { emit, setApiForTests, type EvraApi, type ItemStatus, type MeetingSummary, type OpenPromise } from "@/bridge";
import { dayLabel } from "@/format";
import { DETAIL, MEETING, makeFakeApi } from "@/test/fakeApi";

afterEach(() => {
  vi.useRealTimers();
  setApiForTests(null);
});

const PRIYA = { id: "p1", name: "Priya" };
const DESIGN: MeetingSummary = { ...MEETING, id: "m2", title: "Design sync", started_at: new Date(2026, 8, 21, 10, 0).getTime() };
const SEND: OpenPromise = {
  id: "i1",
  text: "Send the proposal",
  due: "by Thursday",
  owner: "You",
  meeting_id: "m1",
  meeting_title: "Weekly 1:1",
  started_at: MEETING.started_at,
  person: PRIYA,
  utterance_id: "u2",
  start_ms: 110_000,
};
const DECK: OpenPromise = {
  ...SEND,
  id: "i3",
  text: "Share the deck",
  due: null,
  meeting_id: "m2",
  meeting_title: "Design sync",
  started_at: DESIGN.started_at,
  person: null,
  utterance_id: null,
  start_ms: null,
};
const MARKETING: OpenPromise = {
  ...SEND,
  id: "i2",
  text: "Tell marketing about October 14",
  due: "today",
  owner: "Them",
  utterance_id: "u1",
  start_ms: 65_000,
};

/** Four promises from one 1:1, to hold several of one list at once. */
const FOUR: OpenPromise[] = ["Send the proposal", "Share the deck", "Book the offsite", "Review the budget"].map(
  (text, i) => ({ ...DECK, id: `r${i}`, text, meeting_id: "m1", meeting_title: "Weekly 1:1", started_at: MEETING.started_at }),
);
const [R0, R1, R2, R3] = FOUR;

type Lists = { you: OpenPromise[]; them: OpenPromise[] };

/** Python's side: the promises still open, saved statuses, and the two meetings they come from.
 *  Those set aside are listed apart, the most recently set aside first. */
function promisesApi(lists: Lists = { you: [SEND, DECK], them: [MARKETING] }, overrides: Partial<EvraApi> = {}): EvraApi {
  const saved = new Map<string, ItemStatus>();
  let aside: string[] = []; // the most recently set aside first
  const all = () => [...lists.you, ...lists.them];
  const open = (p: OpenPromise) => (saved.get(p.id) ?? "open") === "open";
  return makeFakeApi({
    list_meetings: vi.fn(async () => [MEETING, DESIGN]),
    get_meeting: vi.fn(async (id: string) => (id === "m2" ? { ...DETAIL, meeting: DESIGN } : DETAIL)),
    list_promises: vi.fn(async () => ({
      you: lists.you.filter(open),
      them: lists.them.filter(open),
      set_aside: aside.map((id) => all().find((p) => p.id === id)!),
    })),
    set_item_status: vi.fn(async (id: string, status: ItemStatus) => {
      saved.set(id, status);
      aside = [...(status === "dismissed" ? [id] : []), ...aside.filter((known) => known !== id)];
      return { ok: true };
    }),
    ...overrides,
  });
}

async function openPromises(count = 3, first = "Send the proposal") {
  await userEvent.click(await screen.findByRole("button", { name: `Promises ${count} open` }));
  await screen.findByRole("checkbox", { name: `Done: ${first}` });
}

/** The page with the four promises, and the clock in the test's hands. */
async function openFour(): Promise<EvraApi> {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const api = promisesApi({ you: FOUR, them: [] });
  setApiForTests(api);
  render(<App />);
  await openPromises(4);
  return api;
}

const later = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const tick = (text: string) => userEvent.click(screen.getByRole("checkbox", { name: `Done: ${text}` }));
const setAside = (text: string) => userEvent.click(within(row(text)).getByRole("button", { name: "Not a promise" }));

/** "You promised" as it reads: each task, marked ✓ when done and – when set aside. */
function you(): string[] {
  const list = screen.getByRole("region", { name: "You promised" });
  return within(list)
    .getAllByRole("listitem")
    .map((li) => {
      const text = li.querySelector("p")?.textContent ?? "";
      if (within(li).getByRole<HTMLInputElement>("checkbox").checked) return `${text} ✓`;
      return li.textContent?.includes("Set aside") ? `${text} –` : text;
    });
}

/** Python says the promises changed (as after a saved tick), and the window reads them again. */
async function changed(api: EvraApi, listed: Lists) {
  act(() => emit("promises.changed", {}));
  await waitFor(() => expect(api.list_promises).toHaveLastResolvedWith(expect.objectContaining(listed)));
  await act(async () => {}); // and shows what it read
}

function row(text: string): HTMLElement {
  return screen.getByText(text).closest("li")!;
}

/** A section's rows, as their Done boxes name them. */
function boxes(section: string): string[] {
  const list = screen.getByRole("region", { name: section });
  return within(list)
    .getAllByRole("checkbox")
    .map((box) => box.getAttribute("aria-label") ?? "");
}

it("lists promises by direction", async () => {
  setApiForTests(promisesApi());
  render(<App />);
  await openPromises();
  expect(screen.getByRole("heading", { level: 1, name: "Open promises" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Promises 3 open" })).toHaveAttribute("aria-current", "page");
  expect(boxes("You promised")).toEqual(["Done: Send the proposal", "Done: Share the deck"]);
  expect(boxes("They promised")).toEqual(["Done: Tell marketing about October 14"]);
  const send = row("Send the proposal");
  expect(send).toHaveTextContent("by Thursday");
  const day = dayLabel(MEETING.started_at, Date.now());
  expect(within(send).getByRole("button", { name: `Priya · Weekly 1:1 · ${day}` })).toBeInTheDocument();
  expect(within(send).getByRole("button", { name: "Jump to 01:50 in the transcript" })).toBeInTheDocument();
  const deck = row("Share the deck"); // no one named yet, and no transcript line to open
  const designDay = dayLabel(DESIGN.started_at, Date.now());
  expect(within(deck).getByRole("button", { name: `Them · Design sync · ${designDay}` })).toBeInTheDocument();
  expect(within(deck).queryByRole("button", { name: /^Jump to/ })).toBeNull();
  // the meeting the rail had open is not marked while the page is open
  expect(screen.getByRole("button", { name: /^Weekly 1:1/ })).not.toHaveAttribute("aria-current");
});

it("says when nothing is open", async () => {
  setApiForTests(makeFakeApi());
  render(<App />);
  await userEvent.click(await screen.findByRole("button", { name: "Promises" }));
  expect(
    await screen.findByText("No open promises. Action items from your 1:1s and your chats show up here until you tick them done."),
  ).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "You promised" })).toBeNull();
});

it("ticks a promise done", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const api = promisesApi();
  setApiForTests(api);
  render(<App />);
  await openPromises();
  await userEvent.click(screen.getByRole("checkbox", { name: "Done: Send the proposal" }));
  expect(api.set_item_status).toHaveBeenCalledWith("i1", "done");
  const send = row("Send the proposal");
  expect(within(send).getByRole("checkbox")).toBeChecked();
  expect(send).toHaveTextContent("Done");
  expect(within(send).queryByRole("button", { name: "Not a promise" })).toBeNull();
  expect(screen.getByRole("button", { name: "Promises 2 open" })).toBeInTheDocument(); // at once
  // Python no longer lists it: the row keeps its place, ticked, with Undo, for its 5 seconds
  await changed(api, { you: [DECK], them: [MARKETING] });
  expect(boxes("You promised")).toEqual(["Done: Send the proposal", "Done: Share the deck"]);
  expect(within(row("Send the proposal")).getByRole("button", { name: "Undo" })).toBeInTheDocument();
  await act(() => vi.advanceTimersByTimeAsync(4_000));
  expect(within(row("Send the proposal")).getByRole("button", { name: "Undo" })).toBeInTheDocument();
  await act(() => vi.advanceTimersByTimeAsync(1_100));
  expect(screen.queryByText("Send the proposal")).toBeNull(); // then it leaves
  expect(boxes("You promised")).toEqual(["Done: Share the deck"]);
  expect(screen.getByRole("button", { name: "Promises 2 open" })).toBeInTheDocument();
});

it("undo brings a promise back", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const api = promisesApi();
  setApiForTests(api);
  render(<App />);
  await openPromises();
  await userEvent.click(screen.getByRole("checkbox", { name: "Done: Send the proposal" }));
  await changed(api, { you: [DECK], them: [MARKETING] }); // the refresh no longer lists it
  await userEvent.click(within(row("Send the proposal")).getByRole("button", { name: "Undo" }));
  expect(api.set_item_status).toHaveBeenLastCalledWith("i1", "open");
  const box = screen.getByRole("checkbox", { name: "Done: Send the proposal" });
  expect(box).not.toBeChecked();
  expect(box).toHaveFocus(); // the keyboard stays on the row
  expect(boxes("You promised")).toEqual(["Done: Send the proposal", "Done: Share the deck"]); // in place
  expect(screen.getByRole("button", { name: "Promises 3 open" })).toBeInTheDocument();
  await changed(api, { you: [SEND, DECK], them: [MARKETING] });
  await act(() => vi.advanceTimersByTimeAsync(6_000)); // its 5 seconds no longer run
  expect(boxes("You promised")).toEqual(["Done: Send the proposal", "Done: Share the deck"]);
  expect(within(row("Send the proposal")).getByRole("button", { name: "Not a promise" })).toBeInTheDocument();
});

it("lets a promise done go 5 seconds after the tick when the clock steps back", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const api = promisesApi();
  setApiForTests(api);
  render(<App />);
  await openPromises();
  await tick("Send the proposal");
  await changed(api, { you: [DECK], them: [MARKETING] });
  await later(1_000);
  act(() => vi.setSystemTime(Date.now() - 60_000)); // Windows sets the clock back a minute
  await later(3_000);
  expect(within(row("Send the proposal")).getByRole("button", { name: "Undo" })).toBeInTheDocument();
  await later(1_100);
  expect(screen.queryByText("Send the proposal")).toBeNull(); // it leaves on time all the same
});

it("keeps a promise done for its 5 seconds when the clock steps forward", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const api = promisesApi();
  setApiForTests(api);
  render(<App />);
  await openPromises();
  await tick("Send the proposal");
  await changed(api, { you: [DECK], them: [MARKETING] });
  await later(1_000);
  act(() => vi.setSystemTime(Date.now() + 60_000)); // the clock jumps a minute ahead
  await changed(api, { you: [DECK], them: [MARKETING] }); // and the list is read again
  expect(within(row("Send the proposal")).getByRole("button", { name: "Undo" })).toBeInTheDocument();
  await later(3_000);
  expect(within(row("Send the proposal")).getByRole("button", { name: "Undo" })).toBeInTheDocument();
  await later(1_100);
  expect(screen.queryByText("Send the proposal")).toBeNull();
});

it("lets a promise done go even when its timer fires a fraction of a millisecond early", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const base = promisesApi();
  let answer: () => void = () => {};
  const api: EvraApi = {
    ...base,
    set_item_status: vi.fn(
      (id: string, status: ItemStatus) =>
        new Promise<{ ok: boolean }>((resolve) => (answer = () => resolve(base.set_item_status(id, status)))),
    ),
  };
  setApiForTests(api);
  render(<App />);
  await openPromises();
  await tick("Send the proposal"); // shown at once; its save waits
  // The page's clock reads a fraction of a millisecond on, so the hold's timer, set again once the
  // save is answered, gets a delay with a fraction, which a timer drops: it would run that
  // fraction before the hold ends.
  act(() => vi.advanceTimersByTime(0.4));
  const timers = vi.spyOn(window, "setTimeout");
  await act(async () => answer()); // the save, then the read it asks for
  const delay = timers.mock.calls.map(([, ms]) => ms ?? 0).findLast((ms) => ms > 4_000)!;
  timers.mockRestore();
  act(() => vi.advanceTimersByTime(Math.floor(delay))); // up to where such a timer runs
  await later(1_000);
  expect(screen.queryByText("Send the proposal")).toBeNull(); // the hold let go all the same
});

it("lets two promises done go when the second's end has passed by the time the page redraws", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const api = promisesApi();
  setApiForTests(api);
  render(<App />);
  await openPromises();
  await tick("Send the proposal");
  act(() => vi.advanceTimersByTime(1.6)); // the second tick a moment later: its hold ends later
  await tick("Share the deck");
  await changed(api, { you: [], them: [MARKETING] });
  // The first hold's timer lets that one go; the page redraws once time has run past the second's
  // end too, so that hold must not be taken as having no time left to wait for.
  await later(5_100);
  await later(100); // where a timer set on that redraw runs
  expect(screen.queryByText("Send the proposal")).toBeNull();
  expect(screen.queryByText("Share the deck")).toBeNull();
});

it("opens the meeting at the line", async () => {
  const shown = vi.spyOn(Element.prototype, "scrollIntoView");
  setApiForTests(promisesApi());
  render(<App />);
  await openPromises();
  // by keyboard: the time tab of the line their promise came from
  within(row("Tell marketing about October 14")).getByRole("button", { name: "Jump to 01:05 in the transcript" }).focus();
  await userEvent.keyboard("{Enter}");
  const transcript = await screen.findByRole("tab", { name: /^Transcript/, selected: true });
  expect(transcript).toHaveFocus(); // the keyboard lands in the meeting
  const line = screen.getByText("Marketing wants October 14.").closest("li");
  expect(line).toHaveAttribute("data-highlighted", "true");
  expect(shown.mock.contexts).toContain(line); // and in view
  expect(screen.getByRole("button", { name: /^Weekly 1:1/ })).toHaveAttribute("aria-current", "true");
  // the meeting link opens the meeting on its note
  await userEvent.click(screen.getByRole("button", { name: "Promises 3 open" }));
  await userEvent.click(within(row("Share the deck")).getByRole("button", { name: /^Them · Design sync/ }));
  expect(await screen.findByRole("heading", { level: 1, name: "Design sync" })).toBeInTheDocument();
  expect(screen.getByRole("tab", { name: "Note" })).toHaveAttribute("aria-selected", "true");
  expect(screen.getByRole("tab", { name: "Note" })).toHaveFocus();
  shown.mockRestore();
});

it("dismisses with not a promise", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const api = promisesApi();
  setApiForTests(api);
  render(<App />);
  await openPromises();
  await userEvent.click(within(row("Send the proposal")).getByRole("button", { name: "Not a promise" }));
  expect(api.set_item_status).toHaveBeenCalledWith("i1", "dismissed");
  const send = row("Send the proposal");
  expect(send).toHaveTextContent("Set aside");
  expect(screen.getByText("Send the proposal")).not.toHaveClass("line-through"); // set aside, not done
  expect(within(send).getByRole("checkbox")).not.toBeChecked();
  expect(within(send).getByRole("button", { name: "Undo" })).toHaveFocus(); // where "Not a promise" was
  expect(screen.getByRole("button", { name: "Promises 2 open" })).toBeInTheDocument(); // at once
  // Python no longer lists it: the row keeps its place, with Undo, for its 5 seconds
  await changed(api, { you: [DECK], them: [MARKETING] });
  expect(boxes("You promised")).toEqual(["Done: Send the proposal", "Done: Share the deck"]);
  await act(() => vi.advanceTimersByTimeAsync(4_000));
  expect(within(row("Send the proposal")).getByRole("button", { name: "Undo" })).toHaveFocus();
  await act(() => vi.advanceTimersByTimeAsync(1_100));
  expect(screen.queryByText("Send the proposal")).toBeNull(); // then it leaves
  expect(screen.getByRole("checkbox", { name: "Done: Share the deck" })).toHaveFocus(); // the next row
  expect(screen.getByRole("button", { name: "Promises 2 open" })).toBeInTheDocument();
});

it("undo puts a set-aside promise back", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const api = promisesApi();
  setApiForTests(api);
  render(<App />);
  await openPromises();
  await userEvent.click(within(row("Send the proposal")).getByRole("button", { name: "Not a promise" }));
  await changed(api, { you: [DECK], them: [MARKETING] }); // the refresh no longer lists it
  await userEvent.keyboard("{Enter}"); // on Undo, which has the focus
  expect(api.set_item_status).toHaveBeenLastCalledWith("i1", "open");
  const box = screen.getByRole("checkbox", { name: "Done: Send the proposal" });
  expect(box).not.toBeChecked();
  expect(box).toHaveFocus(); // the keyboard stays on the row
  expect(boxes("You promised")).toEqual(["Done: Send the proposal", "Done: Share the deck"]); // in place
  expect(screen.getByRole("button", { name: "Promises 3 open" })).toBeInTheDocument();
  await changed(api, { you: [SEND, DECK], them: [MARKETING] });
  await act(() => vi.advanceTimersByTimeAsync(6_000)); // its 5 seconds no longer run
  expect(boxes("You promised")).toEqual(["Done: Send the proposal", "Done: Share the deck"]);
  expect(within(row("Send the proposal")).getByRole("button", { name: "Not a promise" })).toBeInTheDocument();
});

// Several rows of one list held at once (fix round 1): each keeps its place among its neighbours
// while Python's list changes around it, and the focus goes to the row now in its place.

it("keeps two rows ticked top-down in their places through their refreshes and their leaving", async () => {
  const api = await openFour();
  await tick(R0.text);
  await changed(api, { you: [R1, R2, R3], them: [] });
  await later(1_000);
  await tick(R1.text);
  await changed(api, { you: [R2, R3], them: [] });
  expect(you()).toEqual(["Send the proposal ✓", "Share the deck ✓", "Book the offsite", "Review the budget"]);
  await later(4_100); // the first one's 5 seconds are up
  expect(you()).toEqual(["Share the deck ✓", "Book the offsite", "Review the budget"]);
  await later(1_000);
  expect(you()).toEqual(["Book the offsite", "Review the budget"]);
});

it("keeps three rows ticked a second apart in their places until each leaves", async () => {
  const api = await openFour();
  await tick(R0.text);
  await changed(api, { you: [R1, R2, R3], them: [] });
  await later(1_000);
  await tick(R1.text);
  await changed(api, { you: [R2, R3], them: [] });
  await later(1_000);
  await tick(R2.text);
  await changed(api, { you: [R3], them: [] });
  expect(you()).toEqual(["Send the proposal ✓", "Share the deck ✓", "Book the offsite ✓", "Review the budget"]);
  await later(3_100);
  expect(you()).toEqual(["Share the deck ✓", "Book the offsite ✓", "Review the budget"]);
  await later(1_000);
  expect(you()).toEqual(["Book the offsite ✓", "Review the budget"]);
  await later(1_000);
  expect(you()).toEqual(["Review the budget"]);
});

it("keeps a ticked row and the next, set aside, in their places until each leaves", async () => {
  const api = await openFour();
  await tick(R0.text);
  await changed(api, { you: [R1, R2, R3], them: [] });
  await later(1_000);
  await setAside(R1.text);
  await changed(api, { you: [R2, R3], them: [] });
  expect(you()).toEqual(["Send the proposal ✓", "Share the deck –", "Book the offsite", "Review the budget"]);
  await later(4_100);
  expect(you()).toEqual(["Share the deck –", "Book the offsite", "Review the budget"]);
  await later(1_000);
  expect(you()).toEqual(["Book the offsite", "Review the budget"]);
});

it("keeps the second held row in its place when Undo brings it back", async () => {
  const api = await openFour();
  await tick(R0.text);
  await changed(api, { you: [R1, R2, R3], them: [] });
  await later(1_000);
  await tick(R1.text);
  await changed(api, { you: [R2, R3], them: [] });
  expect(you()).toEqual(["Send the proposal ✓", "Share the deck ✓", "Book the offsite", "Review the budget"]);
  await userEvent.click(within(row(R1.text)).getByRole("button", { name: "Undo" }));
  await changed(api, { you: [R1, R2, R3], them: [] }); // Python lists it again
  expect(you()).toEqual(["Send the proposal ✓", "Share the deck", "Book the offsite", "Review the budget"]);
  await later(4_100); // the first one leaves; the second stays where it was
  expect(you()).toEqual(["Share the deck", "Book the offsite", "Review the budget"]);
  await later(2_000);
  expect(you()).toEqual(["Share the deck", "Book the offsite", "Review the budget"]);
});

it("hands the focus to the row now in its place after rows above it have left", async () => {
  const api = await openFour();
  screen.getByRole("checkbox", { name: `Done: ${R0.text}` }).focus();
  await userEvent.keyboard(" ");
  await changed(api, { you: [R1, R2, R3], them: [] });
  await later(1_000);
  const second = screen.getByRole("checkbox", { name: `Done: ${R1.text}` });
  second.focus(); // the next row's box, as Tab reaches it
  await userEvent.keyboard(" ");
  await changed(api, { you: [R2, R3], them: [] });
  await later(4_100); // the row above leaves first
  expect(second).toHaveFocus();
  await later(1_000); // then this one: the row after it is now in its place
  expect(screen.getByRole("checkbox", { name: `Done: ${R2.text}` })).toHaveFocus();
});

it("hands the focus on the same way from a set-aside row's Undo", async () => {
  const api = await openFour();
  screen.getByRole("checkbox", { name: `Done: ${R0.text}` }).focus();
  await userEvent.keyboard(" ");
  await changed(api, { you: [R1, R2, R3], them: [] });
  await later(1_000);
  within(row(R1.text)).getByRole("button", { name: "Not a promise" }).focus();
  await userEvent.keyboard("{Enter}");
  await changed(api, { you: [R2, R3], them: [] });
  const undo = within(row(R1.text)).getByRole("button", { name: "Undo" });
  expect(undo).toHaveFocus();
  await later(4_100);
  expect(undo).toHaveFocus();
  await later(1_000);
  expect(screen.getByRole("checkbox", { name: `Done: ${R2.text}` })).toHaveFocus();
});

it("puts a promise back as Python has it when setting it aside is refused", async () => {
  const answers: ((reply: { ok: boolean }) => void)[] = [];
  const set_item_status = vi.fn(() => new Promise<{ ok: boolean }>((resolve) => answers.push(resolve)));
  setApiForTests(promisesApi(undefined, { set_item_status }));
  render(<App />);
  await openPromises();
  await setAside("Send the proposal");
  expect(set_item_status).toHaveBeenCalledWith("i1", "dismissed");
  expect(within(row("Send the proposal")).getByRole("button", { name: "Undo" })).toHaveFocus(); // at once
  expect(screen.getByRole("button", { name: "Promises 2 open" })).toBeInTheDocument();
  await act(async () => answers[0]({ ok: false })); // Python refuses
  await waitFor(() =>
    expect(within(row("Send the proposal")).getByRole("button", { name: "Not a promise" })).toBeInTheDocument(),
  );
  expect(screen.getByRole("checkbox", { name: "Done: Send the proposal" })).toHaveFocus();
  expect(boxes("You promised")).toEqual(["Done: Send the proposal", "Done: Share the deck"]);
  expect(screen.getByRole("button", { name: "Promises 3 open" })).toBeInTheDocument();
});

it("ticks a promise set aside, and it ends done in its place", async () => {
  const api = promisesApi();
  setApiForTests(api);
  render(<App />);
  await openPromises();
  await setAside("Send the proposal");
  await tick("Send the proposal"); // its Done box still works
  expect(api.set_item_status).toHaveBeenLastCalledWith("i1", "done");
  await changed(api, { you: [DECK], them: [MARKETING] });
  const send = row("Send the proposal");
  expect(within(send).getByRole("checkbox")).toBeChecked();
  expect(send).toHaveTextContent("Done");
  expect(within(send).getByRole("button", { name: "Undo" })).toBeInTheDocument();
  expect(boxes("You promised")).toEqual(["Done: Send the proposal", "Done: Share the deck"]);
});

it("says when the promises couldn't be read, and reads them again when the page opens", async () => {
  const list_promises = vi
    .fn()
    .mockRejectedValueOnce(new Error("gone")) // as the window starts
    .mockRejectedValueOnce(new Error("gone")) // as the page opens
    .mockResolvedValue({ you: [SEND], them: [], set_aside: [] });
  setApiForTests(promisesApi(undefined, { list_promises }));
  render(<App />);
  await userEvent.click(await screen.findByRole("button", { name: "Promises" }));
  const unread = "Evra couldn't read your promises. Open the page again to try once more.";
  expect(await screen.findByText(unread)).toHaveClass("text-muted");
  expect(list_promises).toHaveBeenCalledTimes(2);
  expect(screen.queryByText(/No open promises/)).toBeNull(); // nothing is known: not "none"
  await userEvent.click(screen.getByRole("button", { name: "Promises" })); // open it again
  expect(await screen.findByRole("checkbox", { name: "Done: Send the proposal" })).toBeInTheDocument();
  expect(screen.queryByText(unread)).toBeNull();
  expect(screen.getByRole("button", { name: "Promises 1 open" })).toBeInTheDocument();
});

it("a task said in a chat links to its chat; one whose chat is gone links nowhere", async () => {
  const said = { ...DECK, meeting_id: null, meeting_title: "Quotes", who: "Arjun", remind_at: null };
  const api = promisesApi({ you: [{ ...said, id: "t1", text: "Send it", chat_id: "c1" }, { ...said, id: "t2", text: "Call", chat_id: null }], them: [] });
  setApiForTests(api);
  render(<App />);
  await userEvent.click(await screen.findByRole("button", { name: /^Promises/ }));
  const links = await screen.findAllByRole("button", { name: /^Arjun · Quotes/ });
  expect(links).toHaveLength(1);
  await userEvent.click(links[0]);
  await waitFor(() => expect(api.open_chat).toHaveBeenCalledWith("c1"));
});

it("a clicked reminder opens Promises, where it can come again", async () => {
  const said = { ...DECK, id: "t1", text: "Call the bank", meeting_id: null, meeting_title: "", chat_id: null, remind_at: null };
  const api = promisesApi({ you: [said, DECK], them: [] });
  setApiForTests(api);
  render(<App />);
  await screen.findByRole("button", { name: /^Promises/ });
  act(() => emit("reminder.opened", { ids: ["t1"] }));
  await screen.findByText("Call the bank");
  expect(screen.getAllByText(/Remind me again/)).toHaveLength(1);
  await userEvent.click(screen.getByRole("button", { name: "in an hour" }));
  expect(api.remind_of_task).toHaveBeenCalledWith("t1", "in an hour");
});
