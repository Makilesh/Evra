import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import type { NoteLine, Person, Question } from "@/bridge";
import { MeetingView } from "@/components/MeetingView";
import { DETAIL, MEETING, TODAY } from "@/test/fakeApi";
import type { RenameRefusal, WithRefusal } from "@/usePeople";

const PRIYA: Person = { id: "p1", name: "Priya" };
const PEOPLE: Person[] = [PRIYA, { id: "p2", name: "Sam" }];

function view(extra: Partial<Parameters<typeof MeetingView>[0]> = {}) {
  const props = {
    detail: DETAIL,
    isLive: false,
    noteStatus: undefined,
    hints: undefined,
    canWrite: true,
    notes: [] as NoteLine[],
    notesFailed: false,
    onWrite: vi.fn(),
    onRename: vi.fn(async () => true),
    onAsk: vi.fn(async () => null),
    onPrepareAsk: vi.fn(),
    onItemStatus: vi.fn(),
    onNotes: vi.fn(),
    people: PEOPLE,
    onSetPerson: vi.fn(async (): Promise<WithRefusal | null> => null),
    onRenamePerson: vi.fn(async (): Promise<RenameRefusal | null> => null),
    onRemovePerson: vi.fn(async () => true),
    now: () => TODAY.getTime(),
    ...extra,
  };
  return { props, ...render(<MeetingView {...props} />) };
}

function mockClipboard(writeText: (text: string) => Promise<void>) {
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: vi.fn(writeText) } });
  return navigator.clipboard.writeText as ReturnType<typeof vi.fn>;
}

afterEach(() => {
  Reflect.deleteProperty(navigator, "clipboard");
});

it("opens a finished meeting on its note", () => {
  view();
  expect(screen.getByRole("tab", { name: "Note" })).toHaveAttribute("aria-selected", "true");
  screen.getByText("Launch moves to October 14.");
});

it("opens My notes while live", () => {
  const { rerender, props } = view({ isLive: true });
  expect(screen.getByRole("tab", { name: "My notes" })).toHaveAttribute("aria-selected", "true");
  expect(screen.getByRole("textbox", { name: "Note line 1" })).toHaveFocus();
  // after Stop, the note's progress: linking the typed lines comes first
  rerender(<MeetingView {...props} isLive={false} noteStatus={{ stage: "linking" }} />);
  expect(screen.getByRole("tab", { name: "Note" })).toHaveAttribute("aria-selected", "true");
  expect(screen.getByRole("status")).toHaveTextContent("Linking your notes…");
});

it("opens an empty pad on its line when My notes is clicked", async () => {
  view();
  await userEvent.click(screen.getByRole("tab", { name: "My notes" }));
  expect(screen.getByRole("textbox", { name: "Note line 1" })).toHaveFocus();
});

it("hands each change of the pad on, and the typed time opens the transcript there", async () => {
  const typed: NoteLine = { id: "a", text: "Proposal by Thursday", captured_at: MEETING.started_at + 112_000, pasted: false };
  const { props } = view({ notes: [typed] });
  await userEvent.click(screen.getByRole("tab", { name: "My notes" }));
  await userEvent.type(screen.getByRole("textbox", { name: "Note line 1" }), "!");
  expect(props.onNotes).toHaveBeenLastCalledWith([{ ...typed, text: "Proposal by Thursday!" }]);
  await userEvent.click(screen.getByRole("button", { name: "Jump to 01:52 in the transcript" }));
  expect(screen.getByRole("tab", { name: "Transcript" })).toHaveAttribute("aria-selected", "true");
  expect(screen.getByRole("tab", { name: "Transcript" })).toHaveFocus(); // the keyboard stays in the meeting
  // the line being said when it was typed (01:50)
  expect(screen.getByText("I'll send the proposal by Thursday.").closest("li")).toHaveAttribute("data-highlighted", "true");
});

it("says when the notes couldn't be saved, whichever tab is open", () => {
  view({ notesFailed: true });
  expect(screen.getByRole("alert")).toHaveTextContent(
    "Couldn't save your notes. They stay here; Evra tries again as you type.",
  );
});

it("keeps the tab the owner chose while the note moves on to its next stage", async () => {
  const { rerender, props } = view({ noteStatus: { stage: "writing" } });
  await userEvent.click(screen.getByRole("tab", { name: "Transcript" }));
  rerender(<MeetingView {...props} noteStatus={{ stage: "items" }} />);
  expect(screen.getByRole("tab", { name: "Transcript" })).toHaveAttribute("aria-selected", "true");
});

it("jumps from a citation to its highlighted transcript line", async () => {
  view();
  await userEvent.click(screen.getByRole("button", { name: "Jump to 01:05 in the transcript" }));
  expect(screen.getByRole("tab", { name: "Transcript" })).toHaveAttribute("aria-selected", "true");
  expect(screen.getByRole("tab", { name: "Transcript" })).toHaveFocus();
  expect(screen.getByText("Marketing wants October 14.").closest("li")).toHaveAttribute("data-highlighted", "true");
});

it("renames the meeting in place", async () => {
  const { props } = view();
  await userEvent.click(screen.getByRole("button", { name: "Rename meeting" }));
  const input = screen.getByRole("textbox", { name: "Meeting title" });
  await userEvent.clear(input);
  await userEvent.type(input, "Sync with Priya{Enter}");
  expect(props.onRename).toHaveBeenCalledWith("Sync with Priya");
  expect(screen.queryByRole("textbox", { name: "Meeting title" })).toBeNull();
});

it("gives the focus back to the pencil when a rename is cancelled or saved", async () => {
  const { props } = view();
  await userEvent.click(screen.getByRole("button", { name: "Rename meeting" }));
  await userEvent.type(screen.getByRole("textbox", { name: "Meeting title" }), " notes{Escape}");
  expect(props.onRename).not.toHaveBeenCalled();
  expect(screen.getByRole("heading", { level: 1, name: "Weekly 1:1" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Rename meeting" })).toHaveFocus();
  await userEvent.click(screen.getByRole("button", { name: "Rename meeting" }));
  await userEvent.type(screen.getByRole("textbox", { name: "Meeting title" }), " notes{Enter}");
  expect(props.onRename).toHaveBeenCalledWith("Weekly 1:1 notes");
  expect(await screen.findByRole("button", { name: "Rename meeting" })).toHaveFocus();
});

// The save hands the focus back to the pencil while Enter may still be held: its repeats must
// neither open the title again nor save it again.
it("never lets a held Enter open the title again or save it twice", async () => {
  const { props } = view();
  const pencil = screen.getByRole("button", { name: "Rename meeting" });
  expect(fireEvent.keyDown(pencil, { key: "Enter" })).toBe(true); // a first press still opens it
  expect(fireEvent.keyDown(pencil, { key: "Enter", repeat: true })).toBe(false);
  await userEvent.click(pencil);
  const input = screen.getByRole("textbox", { name: "Meeting title" });
  expect(fireEvent.keyDown(input, { key: "Enter", repeat: true })).toBe(false);
  expect(props.onRename).not.toHaveBeenCalled();
  fireEvent.keyDown(input, { key: "Enter" });
  expect(props.onRename).toHaveBeenCalledTimes(1);
  // the "with" name's button has the same guard
  expect(fireEvent.keyDown(screen.getByRole("button", { name: "Add who it was with" }), { key: "Enter", repeat: true })).toBe(false);
});

it("says why a rename wasn't saved, and keeps it open", async () => {
  const onRename = vi
    .fn<(title: string) => Promise<boolean>>()
    .mockResolvedValueOnce(false)
    .mockRejectedValueOnce(new Error("gone"));
  view({ onRename });
  await userEvent.click(screen.getByRole("button", { name: "Rename meeting" }));
  const input = screen.getByRole("textbox", { name: "Meeting title" });
  // an empty title is never sent
  await userEvent.clear(input);
  await userEvent.keyboard("  {Enter}");
  expect(await screen.findByText("Type a name, or press Escape to keep the old one.")).toBeInTheDocument();
  expect(onRename).not.toHaveBeenCalled();
  const sorry = "Couldn't save that name. Try again, or press Escape to keep the old one.";
  for (const tried of ["Planning", "Retro"]) {
    // Python's refusal (it gives no reason) and a save that throws say the same
    await userEvent.clear(input);
    await userEvent.type(input, `${tried}{Enter}`);
    expect(await screen.findByText(sorry)).toBeInTheDocument();
    expect(input).toHaveFocus();
    expect(input).toHaveAttribute("aria-invalid", "true");
  }
  expect(onRename.mock.calls).toEqual([["Planning"], ["Retro"]]);
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByText(sorry)).toBeNull();
  expect(screen.getByRole("button", { name: "Rename meeting" })).toHaveFocus();
});

it("shows the capture notes from the recording", () => {
  view({ hints: ["No system audio arrived."] });
  expect(screen.getByRole("list", { name: "Capture notes" })).toHaveTextContent("No system audio arrived.");
});

it("shows the title, then the day, time, length and kind of meeting", () => {
  view();
  expect(screen.getByRole("heading", { level: 1, name: "Weekly 1:1" })).toBeInTheDocument();
  expect(screen.getByText(/^Mon 28 Sept? · 13:51 · 12 min · 1:1$/)).toBeInTheDocument();
});

it("says when a recording was cut short by Evra closing, and that its transcript is kept", () => {
  const { unmount } = view();
  expect(screen.queryByText(/stopped at/)).toBeNull();
  unmount();
  view({ detail: { ...DETAIL, meeting: { ...MEETING, state: "failed" } } });
  expect(screen.getByText("This recording stopped at 14:03, when Evra closed. Its transcript up to then is kept.")).toBeInTheDocument();
});

it("stamps how many points the check removed, when it removed any", () => {
  const { unmount } = view();
  expect(screen.queryByText(/removed/)).toBeNull();
  unmount();
  view({ detail: { ...DETAIL, note: { ...DETAIL.note!, dropped: 3 } } });
  expect(screen.getByText("3 points removed: not in what was said")).toBeInTheDocument();
});

it("gives a meeting of another year its year, on the page and in the copied note", async () => {
  const lastYear = { ...MEETING, started_at: new Date(2025, 8, 28, 13, 51).getTime() };
  view({ detail: { ...DETAIL, meeting: lastYear } });
  expect(screen.getByText(/^Sun 28 Sept? 2025 · 13:51 · 12 min · 1:1$/)).toBeInTheDocument();
  const writeText = mockClipboard(async () => undefined);
  await userEvent.click(screen.getByRole("button", { name: "Copy as Markdown" }));
  expect(writeText.mock.calls[0][0]).toMatch(/^# Weekly 1:1\nSun 28 Sept? 2025 · 13:51 · 12 min · 1:1\n\n/);
});

it("names who the 1:1 was with", async () => {
  const { props, rerender } = view();
  // no one yet: the date line offers to say who it was with
  await userEvent.click(screen.getByRole("button", { name: "Add who it was with" }));
  const input = screen.getByRole("combobox", { name: "Who the 1:1 was with" });
  expect(input).toHaveFocus();
  expect(input).toHaveValue("");
  const listed = document.getElementById(input.getAttribute("list") ?? "")?.querySelectorAll("option");
  expect(Array.from(listed ?? [], (option) => option.value)).toEqual(["Priya", "Sam"]);
  await userEvent.type(input, "Priya{Enter}");
  expect(props.onSetPerson).toHaveBeenCalledWith("Priya");
  expect(screen.queryByRole("combobox", { name: "Who the 1:1 was with" })).toBeNull();
  // Python said who it was with: the header names them, the name a quiet button
  rerender(<MeetingView {...props} detail={{ ...DETAIL, with: PRIYA }} />);
  const named = screen.getByRole("button", { name: "1:1 with Priya" });
  expect(named).toHaveTextContent(/^Priya$/);
  expect(named.closest("p")).toHaveTextContent(/^Mon 28 Sept? · 13:51 · 12 min · 1:1 with Priya$/);
  // Escape leaves it as it was
  await userEvent.click(named);
  const again = screen.getByRole("combobox", { name: "Who the 1:1 was with" });
  expect(again).toHaveValue("Priya");
  await userEvent.type(again, " Shah{Escape}");
  expect(props.onSetPerson).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("button", { name: "1:1 with Priya" })).toHaveFocus();
  // an emptied name says it was with no one
  await userEvent.click(screen.getByRole("button", { name: "1:1 with Priya" }));
  await userEvent.clear(screen.getByRole("combobox", { name: "Who the 1:1 was with" }));
  await userEvent.keyboard("  {Enter}");
  expect(props.onSetPerson).toHaveBeenLastCalledWith("");
});

it("never lets the Enter that saves the name press the button the focus returns to", async () => {
  view();
  await userEvent.click(screen.getByRole("button", { name: "Add who it was with" }));
  const input = screen.getByRole("combobox", { name: "Who the 1:1 was with" });
  // a cancelled keydown sends no keypress, so the button never opens the input again
  expect(fireEvent.keyDown(input, { key: "Enter" })).toBe(false);
  expect(await screen.findByRole("button", { name: "Add who it was with" })).toHaveFocus();
});

it("keeps the name open when Evra refuses it", async () => {
  const onSetPerson = vi.fn(async (): Promise<WithRefusal | null> => "reserved");
  view({ onSetPerson });
  await userEvent.click(screen.getByRole("button", { name: "Add who it was with" }));
  await userEvent.type(screen.getByRole("combobox", { name: "Who the 1:1 was with" }), "you{Enter}");
  expect(await screen.findByText("Evra shows you as “You”. Pick another name.")).toBeInTheDocument();
  const input = screen.getByRole("combobox", { name: "Who the 1:1 was with" });
  expect(input).toHaveFocus();
  expect(input).toHaveValue("you");
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByText("Evra shows you as “You”. Pick another name.")).toBeNull();
});

it("says when the name couldn't be saved, and keeps it open", async () => {
  const onSetPerson = vi
    .fn<(name: string) => Promise<WithRefusal | null>>()
    .mockResolvedValueOnce("invalid")
    .mockRejectedValueOnce(new Error("gone"));
  view({ onSetPerson });
  await userEvent.click(screen.getByRole("button", { name: "Add who it was with" }));
  const input = screen.getByRole("combobox", { name: "Who the 1:1 was with" });
  const sorry = "Couldn't save that name. Try again, or press Escape to keep the old one.";
  for (const tried of ["Priya", "Sam"]) {
    // a refusal Evra has no other words for (M3), and a save that throws, say the same
    await userEvent.clear(input);
    await userEvent.type(input, `${tried}{Enter}`);
    expect(await screen.findByText(sorry)).toBeInTheDocument();
    expect(input).toHaveFocus();
    expect(input).toHaveAttribute("aria-invalid", "true");
  }
  expect(onSetPerson.mock.calls).toEqual([["Priya"], ["Sam"]]);
});

const WITH_PRIYA = { ...DETAIL, with: PRIYA };

async function openRename() {
  await userEvent.click(screen.getByRole("button", { name: "1:1 with Priya" }));
  await userEvent.click(screen.getByRole("button", { name: "Rename Priya everywhere" }));
  // no suggestions while renaming: a name someone else has is no choice, so it is a plain text box
  return screen.getByRole("textbox", { name: "Who the 1:1 was with" });
}

it("offers no rename or remove before anyone is named", async () => {
  view();
  await userEvent.click(screen.getByRole("button", { name: "Add who it was with" }));
  expect(screen.queryByRole("button", { name: /everywhere|from all meetings/ })).toBeNull();
});

it("rename everywhere renames the person", async () => {
  const { props, rerender } = view({ detail: WITH_PRIYA });
  const input = await openRename();
  expect(screen.getByRole("button", { name: "Remove Priya from all meetings" })).toBeInTheDocument();
  expect(input).toHaveFocus();
  expect(input).toHaveValue("Priya");
  await userEvent.type(input, " Shah{Enter}");
  expect(props.onRenamePerson).toHaveBeenCalledWith("p1", "Priya Shah");
  expect(props.onSetPerson).not.toHaveBeenCalled();
  expect(screen.queryByRole("textbox", { name: "Who the 1:1 was with" })).toBeNull();
  rerender(<MeetingView {...props} detail={{ ...DETAIL, with: { id: "p1", name: "Priya Shah" } }} />);
  expect(screen.getByRole("button", { name: "1:1 with Priya Shah" })).toHaveTextContent(/^Priya Shah$/);
});

it("escape in rename mode goes back to the with input", async () => {
  const { props } = view({ detail: WITH_PRIYA });
  await openRename();
  await userEvent.keyboard("{Escape}");
  expect(props.onRenamePerson).not.toHaveBeenCalled();
  expect(screen.getByRole("combobox", { name: "Who the 1:1 was with" })).toHaveValue("Priya");
  expect(screen.getByRole("button", { name: "Rename Priya everywhere" })).toHaveFocus();
});

it.each([
  ["taken", "Someone else already has that name."],
  ["reserved", "Evra shows you as “You”. Pick another name."],
  ["invalid", "Type a name, or press Escape to keep the old one."],
  ["unknown", "Couldn't save that name. Try again, or press Escape to keep the old one."],
  ["failed", "Couldn't save that name. Try again, or press Escape to keep the old one."],
] as const)("a %s name is refused in rename mode", async (reason, said) => {
  const onRenamePerson = vi.fn(async (): Promise<RenameRefusal | null> => reason);
  view({ detail: WITH_PRIYA, onRenamePerson });
  const input = await openRename();
  await userEvent.type(input, "x{Enter}");
  expect(await screen.findByText(said)).toBeInTheDocument();
  expect(screen.getByRole("textbox", { name: "Who the 1:1 was with" })).toHaveFocus();
});

it("a taken name is refused", async () => {
  const onRenamePerson = vi.fn(async (): Promise<RenameRefusal | null> => "taken");
  view({ detail: WITH_PRIYA, onRenamePerson });
  const input = await openRename();
  await userEvent.clear(input);
  await userEvent.type(input, "Sam{Enter}");
  expect(await screen.findByText("Someone else already has that name.")).toBeInTheDocument();
  expect(input).toHaveAttribute("aria-invalid", "true");
  expect(input).toHaveValue("Sam");
});

it("the quiet buttons are reached by Tab", async () => {
  view({ detail: WITH_PRIYA });
  await userEvent.click(screen.getByRole("button", { name: "1:1 with Priya" }));
  await userEvent.tab();
  const rename = screen.getByRole("button", { name: "Rename Priya everywhere" });
  expect(rename).toHaveFocus();
  expect(screen.getByRole("combobox", { name: "Who the 1:1 was with" })).toBeInTheDocument();
  await userEvent.tab();
  expect(screen.getByRole("button", { name: "Remove Priya from all meetings" })).toHaveFocus();
  // the focus leaving the block closes the input
  await userEvent.tab();
  expect(screen.queryByRole("combobox", { name: "Who the 1:1 was with" })).toBeNull();
});

it("remove asks first and Keep keeps the person", async () => {
  const { props } = view({ detail: WITH_PRIYA });
  await userEvent.click(screen.getByRole("button", { name: "1:1 with Priya" }));
  await userEvent.click(screen.getByRole("button", { name: "Remove Priya from all meetings" }));
  expect(screen.getByText("Remove Priya from all meetings? They will show as Them again.")).toBeInTheDocument();
  const keep = screen.getByRole("button", { name: "Keep" });
  expect(keep).toHaveFocus();
  await userEvent.click(keep);
  expect(props.onRemovePerson).not.toHaveBeenCalled();
  expect(screen.queryByText(/They will show as Them again/)).toBeNull();
  expect(screen.getByRole("button", { name: "Remove Priya from all meetings" })).toHaveFocus();
  expect(screen.getByRole("combobox", { name: "Who the 1:1 was with" })).toBeInTheDocument();
});

it("remove from all meetings", async () => {
  const { props, rerender } = view({ detail: WITH_PRIYA });
  await userEvent.click(screen.getByRole("button", { name: "1:1 with Priya" }));
  await userEvent.click(screen.getByRole("button", { name: "Remove Priya from all meetings" }));
  await userEvent.click(screen.getByRole("button", { name: "Remove" }));
  expect(props.onRemovePerson).toHaveBeenCalledWith("p1");
  rerender(<MeetingView {...props} detail={DETAIL} />);
  const line = screen.getByRole("button", { name: "Add who it was with" }).closest("p");
  expect(line).toHaveTextContent(/^Mon 28 Sept? · 13:51 · 12 min · 1:1 · Add who it was with$/);
  expect(screen.queryByText(/They will show as Them again/)).toBeNull();
});

it("says when a person couldn't be removed, and keeps the question open", async () => {
  const onRemovePerson = vi.fn(async () => false);
  view({ detail: WITH_PRIYA, onRemovePerson });
  await userEvent.click(screen.getByRole("button", { name: "1:1 with Priya" }));
  await userEvent.click(screen.getByRole("button", { name: "Remove Priya from all meetings" }));
  await userEvent.click(screen.getByRole("button", { name: "Remove" }));
  expect(await screen.findByText("Evra couldn't remove them. Try again.")).toBeInTheDocument();
});

it("copies who the 1:1 was with", async () => {
  const writeText = mockClipboard(async () => {});
  view({ detail: { ...DETAIL, with: PRIYA } });
  fireEvent.click(screen.getByRole("button", { name: "Copy as Markdown" }));
  expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
  expect(writeText.mock.calls[0][0]).toMatch(/^# Weekly 1:1\nMon 28 Sept? · 13:51 · 12 min · 1:1 with Priya\n\n/);
});

it("never breaks a date or time in the title", () => {
  view({ detail: { ...DETAIL, meeting: { ...DETAIL.meeting, title: "Recording 2026-11-10 18:09" } } });
  const heading = screen.getByRole("heading", { level: 1, name: "Recording 2026-11-10 18:09" });
  expect(within(heading).getByText("2026-11-10")).toHaveClass("whitespace-nowrap");
  expect(within(heading).getByText("18:09")).toHaveClass("whitespace-nowrap");
});

it("shows where and how the note was written", () => {
  view();
  expect(screen.getByText("Written on this PC")).toBeInTheDocument();
  expect(screen.getByText("gemma4:12b")).toBeInTheDocument();
  expect(screen.getByText("2 points checked against the transcript")).toBeInTheDocument();
});

it("keeps the stamp and Copy away while a new note is written", () => {
  view({ noteStatus: { stage: "writing" } });
  expect(screen.queryByText("Written on this PC")).toBeNull();
  expect(screen.queryByRole("button", { name: "Copy as Markdown" })).toBeNull();
});

it("names the transcript tab without its line count", () => {
  view();
  const tab = screen.getByRole("tab", { name: "Transcript" });
  expect(tab).toHaveTextContent("2 lines");
});

it("copies the note as Markdown", async () => {
  const writeText = mockClipboard(async () => {});
  view();
  fireEvent.click(screen.getByRole("button", { name: "Copy as Markdown" }));
  expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
  const text = writeText.mock.calls[0][0] as string;
  expect(text).toMatch(/^# Weekly 1:1\nMon 28 Sept? · 13:51 · 12 min · 1:1\n\n## Summary\n/);
  expect(text).toContain("- Launch moves to October 14. (01:05)");
});

// jsdom has no layout, so the strip's fit is pinned by its parts (index.css's rules in
// page.test.ts): the head is the size container, Copy ends the strip by its own margin and keeps
// one height, and its words are the part that folds away.
it("builds the tab strip so it can fit a narrow window", () => {
  view();
  expect(screen.getByRole("tablist", { name: "Meeting" }).closest(".meeting-head")).not.toBeNull();
  const copy = screen.getByRole("button", { name: "Copy as Markdown" });
  expect(copy).toHaveClass("ml-auto", "relative", "min-h-8");
  expect(within(copy).getByText("Copy as Markdown")).toHaveClass("copy-label");
});

it("says when the note could not be copied, with the icon too", async () => {
  mockClipboard(async () => {
    throw new Error("denied");
  });
  view();
  const copy = screen.getByRole("button", { name: "Copy as Markdown" });
  expect(copy.querySelector("circle")).toBeNull(); // the copy icon, not the alert
  fireEvent.click(copy);
  // folded, the alert icon alone shows it failed
  expect(await screen.findByRole("button", { name: "Couldn't copy" })).toBe(copy);
  expect(copy.querySelector("circle")).not.toBeNull();
});

it("arrow keys cycle note, transcript, ask and my notes", async () => {
  view();
  const note = screen.getByRole("tab", { name: "Note" });
  const transcript = screen.getByRole("tab", { name: "Transcript" });
  const ask = screen.getByRole("tab", { name: "Ask" });
  const notes = screen.getByRole("tab", { name: "My notes" });
  expect(note).toHaveAttribute("tabindex", "0");
  expect(transcript).toHaveAttribute("tabindex", "-1");
  expect(ask).toHaveAttribute("tabindex", "-1");
  expect(notes).toHaveAttribute("tabindex", "-1");
  note.focus();
  await userEvent.keyboard("{ArrowRight}");
  expect(transcript).toHaveAttribute("aria-selected", "true");
  expect(transcript).toHaveFocus();
  expect(note).toHaveAttribute("tabindex", "-1");
  await userEvent.keyboard("{ArrowRight}");
  expect(ask).toHaveAttribute("aria-selected", "true");
  expect(ask).toHaveFocus();
  expect(screen.getByRole("textbox", { name: "Ask about this meeting" })).toBeInTheDocument();
  await userEvent.keyboard("{ArrowRight}");
  expect(notes).toHaveAttribute("aria-selected", "true");
  expect(notes).toHaveFocus(); // the empty pad leaves the focus on the tab strip
  expect(screen.getByRole("textbox", { name: "Note line 1" })).toBeInTheDocument();
  await userEvent.keyboard("{ArrowRight}");
  expect(note).toHaveAttribute("aria-selected", "true");
  expect(note).toHaveFocus();
  await userEvent.keyboard("{ArrowLeft}");
  expect(notes).toHaveAttribute("aria-selected", "true");
  expect(notes).toHaveFocus();
  await userEvent.keyboard("{ArrowLeft}");
  expect(ask).toHaveAttribute("aria-selected", "true");
});

it("asks on the Ask tab, keeps Copy for the note, and jumps from an answer to its line", async () => {
  const answered: Question = {
    id: "q1",
    text: "What date does marketing want?",
    asked_at: 1,
    state: "answered",
    points: [{ text: "October 14.", citations: [{ utterance_id: "u1", start_ms: 65_000 }] }],
    excerpt: false,
    model: "gemma4:12b",
  };
  const { props } = view({ detail: { ...DETAIL, questions: [answered] } });
  await userEvent.click(screen.getByRole("tab", { name: "Ask" }));
  expect(props.onPrepareAsk).toHaveBeenCalledTimes(1);
  expect(screen.queryByRole("button", { name: "Copy as Markdown" })).toBeNull();
  expect(screen.getByRole("heading", { name: "What date does marketing want?" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "What did we decide?" }));
  expect(props.onAsk).toHaveBeenCalledWith("What did we decide?");
  await userEvent.click(screen.getByRole("button", { name: "Jump to 01:05 in the transcript" }));
  expect(screen.getByRole("tab", { name: "Transcript" })).toHaveAttribute("aria-selected", "true");
  expect(screen.getByRole("tab", { name: "Transcript" })).toHaveFocus();
  expect(screen.getByText("Marketing wants October 14.").closest("li")).toHaveAttribute("data-highlighted", "true");
});
