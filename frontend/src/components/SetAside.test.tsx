import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import App from "@/App";
import { setApiForTests, type EvraApi, type ItemStatus, type OpenPromise } from "@/bridge";
import { dayLabel } from "@/format";
import { DETAIL, MEETING, makeFakeApi } from "@/test/fakeApi";

afterEach(() => {
  vi.useRealTimers();
  setApiForTests(null);
});

const PRIYA = { id: "p1", name: "Priya" };
const ROW: OpenPromise = {
  id: "r0",
  text: "Send the proposal",
  due: null,
  owner: "You",
  meeting_id: "m1",
  meeting_title: "Weekly 1:1",
  started_at: MEETING.started_at,
  person: PRIYA,
  utterance_id: null,
  start_ms: null,
};
/** Four promises from one 1:1, in its note's order. */
const [R0, R1, R2, R3] = ["Send the proposal", "Share the deck", "Book the offsite", "Review the budget"].map(
  (text, i): OpenPromise => ({ ...ROW, id: `r${i}`, text }),
);
const MARKETING: OpenPromise = {
  ...ROW,
  id: "i2",
  text: "Tell marketing about October 14",
  due: "today",
  owner: "Them",
  utterance_id: "u1",
  start_ms: 65_000,
};

const [T0, T1] = ["Tell marketing about October 14", "Check the travel policy"].map(
  (text, i): OpenPromise => ({ ...MARKETING, id: `t${i}`, text }),
);

/** Python's side: the promises in their notes' order, those set aside listed apart (the most
 *  recently set aside first), and whether a save is refused. The meeting's note lists the tasks
 *  not set aside, as `note_view` does. */
function promisesApi(all: OpenPromise[], setAside: OpenPromise[] = [], refuse = () => false): EvraApi {
  const status = new Map<string, ItemStatus>(setAside.map((p) => [p.id, "dismissed"]));
  let aside = setAside.map((p) => p.id);
  const open = (p: OpenPromise) => (status.get(p.id) ?? "open") === "open";
  const tasks = () =>
    all
      .filter((p) => status.get(p.id) !== "dismissed")
      .map((p) => ({
        text: `${p.owner}: ${p.text}`,
        citations: [],
        item: { id: p.id, kind: "action_item" as const, status: status.get(p.id) ?? "open", owner: p.owner, due: p.due },
      }));
  return makeFakeApi({
    list_meetings: vi.fn(async () => [MEETING]),
    get_meeting: vi.fn(async () => ({
      ...DETAIL,
      note: { ...DETAIL.note!, sections: [DETAIL.note!.sections[0], { id: "action_items", title: "Action items", blocks: tasks() }] },
    })),
    list_promises: vi.fn(async () => ({
      you: all.filter((p) => p.owner === "You" && open(p)),
      them: all.filter((p) => p.owner === "Them" && open(p)),
      set_aside: aside.map((id) => all.find((p) => p.id === id)!),
    })),
    set_item_status: vi.fn(async (id: string, next: ItemStatus) => {
      if (refuse()) return { ok: false };
      status.set(id, next);
      aside = [...(next === "dismissed" ? [id] : []), ...aside.filter((known) => known !== id)];
      return { ok: true };
    }),
  });
}

async function openPromises(open: number) {
  await userEvent.click(await screen.findByRole("button", { name: `Promises ${open} open` }));
  await screen.findByRole("heading", { name: "Open promises" });
}

/** The Set aside section's rows, as their Put back buttons name them. */
function setAside(): string[] {
  const section = screen.getByRole("region", { name: "Set aside" });
  return within(section)
    .queryAllByRole("button", { name: /^Put back: / })
    .map((button) => button.getAttribute("aria-label") ?? "");
}

/** A list as it reads: each task by its Done box. */
function rows(section: "You promised" | "They promised"): string[] {
  const list = screen.getByRole("region", { name: section });
  return within(list)
    .getAllByRole("checkbox")
    .map((box) => box.getAttribute("aria-label") ?? "");
}

const you = () => rows("You promised");

const later = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

it("lists the promises set aside in a section of their own, folded until Show", async () => {
  setApiForTests(promisesApi([R0, R1, MARKETING], [MARKETING, R1]));
  render(<App />);
  await openPromises(1);
  const section = screen.getByRole("region", { name: "Set aside" });
  expect(within(section).getByRole("heading", { level: 2, name: "Set aside" })).toBeInTheDocument();
  const toggle = within(section).getByRole("button", { name: "Show 2 set aside" });
  expect(toggle).toHaveTextContent("Show 2");
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(setAside()).toEqual([]); // folded
  await userEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  expect(toggle).toHaveAccessibleName("Hide set aside");
  expect(toggle).toHaveTextContent("Hide");
  expect(document.getElementById(toggle.getAttribute("aria-controls")!)).toBeInTheDocument();
  // the most recently set aside first, each saying the list it goes back to
  expect(setAside()).toEqual(["Put back: Tell marketing about October 14", "Put back: Share the deck"]);
  const marketing = screen.getByText("Tell marketing about October 14").closest("li")!;
  expect(marketing).toHaveTextContent("today · They promised · Put back");
  expect(within(marketing).getByText("Tell marketing about October 14")).toHaveClass("text-muted");
  expect(within(marketing).queryByRole("checkbox")).toBeNull(); // put it back to tick it
  expect(within(marketing).getByRole("button", { name: "Jump to 01:05 in the transcript" })).toBeInTheDocument();
  const where = `Priya · Weekly 1:1 · ${dayLabel(MEETING.started_at, Date.now())}`;
  expect(within(marketing).getByRole("button", { name: where })).toBeInTheDocument();
  expect(screen.getByText("Share the deck").closest("li")).toHaveTextContent("You promised · Put back");
  expect(you()).toEqual(["Done: Send the proposal"]); // a row shows in one place only
});

it("has no Set aside section with nothing set aside", async () => {
  setApiForTests(promisesApi([R0, MARKETING]));
  render(<App />);
  await openPromises(2);
  expect(screen.queryByRole("region", { name: "Set aside" })).toBeNull();
  expect(screen.queryByRole("button", { name: /set aside/ })).toBeNull();
});

it("puts a promise back in its place in its list, and hands the focus on", async () => {
  const api = promisesApi([R0, R1, R2, R3], [R3, R1]);
  setApiForTests(api);
  render(<App />);
  await openPromises(2);
  await userEvent.click(screen.getByRole("button", { name: "Show 2 set aside" }));
  expect(setAside()).toEqual(["Put back: Review the budget", "Put back: Share the deck"]);
  await userEvent.click(screen.getByRole("button", { name: "Put back: Review the budget" }));
  expect(api.set_item_status).toHaveBeenLastCalledWith("r3", "open");
  expect(setAside()).toEqual(["Put back: Share the deck"]); // gone at once
  expect(screen.getByRole("button", { name: "Put back: Share the deck" })).toHaveFocus();
  await screen.findByRole("checkbox", { name: "Done: Review the budget" });
  expect(you()).toEqual(["Done: Send the proposal", "Done: Book the offsite", "Done: Review the budget"]);
  expect(screen.getByRole("button", { name: "Promises 3 open" })).toBeInTheDocument();
  // the last one: the section goes, and the focus with it to the page's title
  await userEvent.click(screen.getByRole("button", { name: "Put back: Share the deck" }));
  expect(screen.queryByRole("region", { name: "Set aside" })).toBeNull();
  expect(screen.getByRole("heading", { level: 1, name: "Open promises" })).toHaveFocus();
  await screen.findByRole("checkbox", { name: "Done: Share the deck" });
  expect(you()).toEqual([
    "Done: Send the proposal",
    "Done: Share the deck",
    "Done: Book the offsite",
    "Done: Review the budget",
  ]);
  expect(screen.getByRole("button", { name: "Promises 4 open" })).toBeInTheDocument();
});

it("puts a They promised row back in its place in its list", async () => {
  setApiForTests(promisesApi([R0, T0, T1], [T0]));
  render(<App />);
  await openPromises(2);
  await userEvent.click(screen.getByRole("button", { name: "Show 1 set aside" }));
  expect(screen.getByText(T0.text).closest("li")).toHaveTextContent("today · They promised · Put back");
  await userEvent.click(screen.getByRole("button", { name: `Put back: ${T0.text}` }));
  await screen.findByRole("checkbox", { name: `Done: ${T0.text}` });
  expect(rows("They promised")).toEqual([`Done: ${T0.text}`, `Done: ${T1.text}`]);
  expect(screen.getByRole("button", { name: "Promises 3 open" })).toBeInTheDocument();
});

it("shows a promise put back on its meeting's note again", async () => {
  setApiForTests(promisesApi([R0, R1], [R1]));
  render(<App />);
  await openPromises(1);
  await userEvent.click(screen.getByRole("button", { name: "Show 1 set aside" }));
  const where = `Priya · Weekly 1:1 · ${dayLabel(MEETING.started_at, Date.now())}`;
  await userEvent.click(within(screen.getByText("Share the deck").closest("li")!).getByRole("button", { name: where }));
  expect(await screen.findByText("Send the proposal")).toBeInTheDocument(); // the note, without it
  expect(screen.queryByText("Share the deck")).toBeNull();
  await openPromises(1);
  await userEvent.click(screen.getByRole("button", { name: "Show 1 set aside" }));
  await userEvent.click(screen.getByRole("button", { name: "Put back: Share the deck" }));
  await screen.findByRole("checkbox", { name: "Done: Share the deck" });
  await userEvent.click(within(screen.getByText("Share the deck").closest("li")!).getByRole("button", { name: where }));
  expect(await screen.findByText("Share the deck")).toBeInTheDocument(); // on its note again
});

it("puts back one promise for a double-click or a held Enter, not the next one too", async () => {
  const api = promisesApi([R0, R1, R2, R3], [R3, R2, R1]);
  setApiForTests(api);
  render(<App />);
  await openPromises(1);
  await userEvent.click(screen.getByRole("button", { name: "Show 3 set aside" }));
  await userEvent.click(screen.getByRole("button", { name: "Put back: Review the budget" }));
  // a double-click's second click lands on the Put back now in the first one's place
  fireEvent.click(screen.getByRole("button", { name: "Put back: Book the offsite" }), { detail: 2 });
  expect(api.set_item_status).toHaveBeenCalledTimes(1);
  expect(setAside()).toEqual(["Put back: Book the offsite", "Put back: Share the deck"]);
  // a held Enter: its repeats go to the Put back that takes the focus
  expect(screen.getByRole("button", { name: "Put back: Book the offsite" })).toHaveFocus();
  await userEvent.keyboard("{Enter>3/}");
  expect(api.set_item_status).toHaveBeenCalledTimes(2);
  expect(setAside()).toEqual(["Put back: Share the deck"]);
  expect(screen.getByRole("button", { name: "Put back: Share the deck" })).toHaveFocus();
});

it("hands the focus to the row before when the last row is put back", async () => {
  setApiForTests(promisesApi([R0, R1, R2, R3], [R3, R1]));
  render(<App />);
  await openPromises(2);
  await userEvent.click(screen.getByRole("button", { name: "Show 2 set aside" }));
  await userEvent.click(screen.getByRole("button", { name: "Put back: Share the deck" }));
  expect(screen.getByRole("button", { name: "Put back: Review the budget" })).toHaveFocus();
});

it("lists a promise set aside from its list once its Undo time is over, not before", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const api = promisesApi([R0, R1, R2], [R2]);
  setApiForTests(api);
  render(<App />);
  await openPromises(2);
  await userEvent.click(screen.getByRole("button", { name: "Show 1 set aside" }));
  const row = screen.getByText("Send the proposal").closest("li")!;
  await userEvent.click(within(row).getByRole("button", { name: "Not a promise" }));
  await waitFor(() => expect(api.list_promises).toHaveBeenCalledTimes(3)); // read again once saved
  await act(async () => {});
  expect(row).toHaveTextContent("Set aside · Undo"); // still in its list, with Undo
  expect(setAside()).toEqual(["Put back: Book the offsite"]); // and only there
  await later(5_000);
  expect(screen.queryByRole("checkbox", { name: "Done: Send the proposal" })).toBeNull();
  expect(setAside()).toEqual(["Put back: Send the proposal", "Put back: Book the offsite"]);
});

it("sets a promise aside again when its Put back can't be saved", async () => {
  let refusing = true;
  const api = promisesApi([R0, R1], [R1], () => refusing);
  setApiForTests(api);
  render(<App />);
  await openPromises(1);
  await userEvent.click(screen.getByRole("button", { name: "Show 1 set aside" }));
  await userEvent.click(screen.getByRole("button", { name: "Put back: Share the deck" }));
  expect(api.set_item_status).toHaveBeenLastCalledWith("r1", "open");
  expect(await screen.findByRole("button", { name: "Put back: Share the deck" })).toBeInTheDocument();
  expect(you()).toEqual(["Done: Send the proposal"]);
  expect(screen.getByRole("button", { name: "Promises 1 open" })).toBeInTheDocument();
  refusing = false; // and a second try is saved
  await userEvent.click(screen.getByRole("button", { name: "Put back: Share the deck" }));
  await screen.findByRole("checkbox", { name: "Done: Share the deck" });
  expect(screen.queryByRole("region", { name: "Set aside" })).toBeNull();
});

it("folds again with Hide, and each time the page opens", async () => {
  setApiForTests(promisesApi([R0, R1], [R1]));
  render(<App />);
  await openPromises(1);
  const toggle = screen.getByRole("button", { name: "Show 1 set aside" });
  await userEvent.click(toggle);
  await userEvent.click(toggle);
  expect(toggle).toHaveAccessibleName("Show 1 set aside");
  expect(toggle).toHaveFocus();
  expect(toggle).not.toHaveAttribute("aria-controls");
  expect(setAside()).toEqual([]);
  await userEvent.click(toggle);
  await userEvent.click(screen.getByRole("button", { name: /^Settings/ }));
  await openPromises(1);
  expect(screen.getByRole("button", { name: "Show 1 set aside" })).toHaveAttribute("aria-expanded", "false");
});
