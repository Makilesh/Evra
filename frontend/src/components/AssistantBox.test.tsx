import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { setApiForTests, type Preset, type Starters } from "@/bridge";
import { CHAT, STARTERS } from "@/test/fakeApi";
import { field, head, openAssistant, openChat, reopen } from "@/test/assistantPage";

afterEach(() => setApiForTests(null));

const NONE: Starters = { promised_this_week: false, overdue: false, decided_last_week: false, catch_up: null, open_from_last: null };

/** Each starter, the preset it sends and whom it is about. */
const FIVE: [string, Preset, string | null][] = [
  ["What did I promise this week?", "promised_this_week", null],
  ["What's overdue?", "overdue", null],
  ["What did we decide last week?", "decided_last_week", null],
  ["Catch me up on Priya", "catch_up", "p1"],
  ["What's still open from my last 1:1 with Priya?", "open_from_last", "p1"],
];

it("starters show only with data", async () => {
  const assistant_starters = vi.fn(async (): Promise<Starters | Record<string, never>> => ({ ...NONE, overdue: true }));
  const api = await openAssistant({ assistant_starters });
  expect(await screen.findByRole("button", { name: "What's overdue?" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "What did I promise this week?" })).toBeNull();
  expect(screen.queryByRole("button", { name: (name) => name.startsWith("Catch me up on") })).toBeNull();

  // read again as the page opens: now there is data for all five
  assistant_starters.mockResolvedValue(STARTERS);
  await reopen();
  for (const [text] of FIVE) expect(await screen.findByRole("button", { name: text })).toBeInTheDocument();
  // General shows its two plain starters instead
  await userEvent.click(screen.getByRole("radio", { name: "General" }));
  expect(screen.getByRole("button", { name: "Draft a short agenda for a 1:1" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Explain something in plain words" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "What's overdue?" })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Explain something in plain words" }));
  expect(api.ask_assistant).toHaveBeenLastCalledWith(null, "general", "Explain something in plain words", true, null, null);

  // each sends its preset, and whom it is about
  for (const [text, preset, person] of FIVE) {
    await userEvent.click(within(head()).getByRole("button", { name: "New chat" }));
    await userEvent.click(await screen.findByRole("button", { name: text }));
    expect(api.ask_assistant).toHaveBeenLastCalledWith(null, "meetings", text, true, preset, person);
  }

  // with nothing to answer from, nothing shows but the box
  assistant_starters.mockResolvedValue({});
  await reopen();
  await userEvent.click(within(head()).getByRole("button", { name: "New chat" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "What's overdue?" })).toBeNull());
  expect(field()).toBeInTheDocument();
});

it("Enter sends, Shift+Enter breaks, Esc stops", async () => {
  const api = await openAssistant();
  await userEvent.type(field(), "  First line{Shift>}{Enter}{/Shift}second line  ");
  expect(field()).toHaveValue("  First line\nsecond line  ");
  expect(api.ask_assistant).not.toHaveBeenCalled();
  await userEvent.keyboard("{Enter}");
  expect(api.ask_assistant).toHaveBeenCalledWith(null, "meetings", "First line\nsecond line", true, null, null);
  await screen.findByRole("heading", { level: 1, name: "Explain rank fusion" });
  expect(field()).toHaveValue("");
  expect(field()).toHaveFocus();

  // while the answer is written, Send is Stop and Enter waits
  expect(screen.queryByRole("button", { name: "Send" })).toBeNull();
  await userEvent.type(field(), "And then?{Enter}");
  expect(api.ask_assistant).toHaveBeenCalledTimes(1);
  expect(field()).toHaveValue("And then?");
  await userEvent.keyboard("{Escape}");
  expect(api.stop_reply).toHaveBeenCalledWith("a1");
  expect(within(screen.getByRole("region", { name: /^First line/ })).getByText("Stopped")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Send" })).toBeInTheDocument();
  expect(field()).toHaveValue("And then?"); // the next question waits in the box
});

it("the slash picker lists step one's commands", async () => {
  const api = await openAssistant();
  await userEvent.type(field(), "/");
  const picker = screen.getByRole("listbox", { name: "Commands" });
  expect(within(picker).getAllByRole("option").map((option) => option.textContent)).toEqual([
    "/promisesYour open promises, both ways",
    "/weekThis week's decisions, promises and open questions",
    "/catchupCatch me up on someone",
    "/generalAsk once in General",
  ]);
  expect(within(picker).getByRole("option", { name: /^\/promises/ })).toHaveAttribute("aria-selected", "true");
  await userEvent.keyboard("{ArrowDown}");
  expect(within(picker).getByRole("option", { name: /^\/week/ })).toHaveAttribute("aria-selected", "true");
  expect(field()).toHaveAttribute("aria-activedescendant", within(picker).getByRole("option", { name: /^\/week/ }).id);
  await userEvent.keyboard("{ArrowUp}{ArrowUp}"); // from the first, up goes round to the last
  expect(within(picker).getByRole("option", { name: /^\/general/ })).toHaveAttribute("aria-selected", "true");
  await userEvent.keyboard("{ArrowDown}{ArrowDown}{Enter}");
  expect(field()).toHaveValue("/week ");
  expect(screen.queryByRole("listbox", { name: "Commands" })).toBeNull();
  expect(api.ask_assistant).not.toHaveBeenCalled(); // picked, not sent

  // typing narrows the list, and Escape closes it without stopping anything
  await userEvent.clear(field());
  await userEvent.type(field(), "/ca");
  expect(within(screen.getByRole("listbox", { name: "Commands" })).getAllByRole("option")).toHaveLength(1);
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("listbox", { name: "Commands" })).toBeNull();
  expect(field()).toHaveValue("/ca");
  expect(api.stop_reply).not.toHaveBeenCalled();
  // a click picks too
  await userEvent.clear(field());
  await userEvent.type(field(), "/");
  await userEvent.click(screen.getByRole("option", { name: /^\/general/ }));
  expect(field()).toHaveValue("/general ");
  expect(field()).toHaveFocus();
});

it("the slash picker opens again after Escape closed it", async () => {
  await openAssistant();
  await userEvent.type(field(), "/");
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("listbox", { name: "Commands" })).toBeNull();
  await userEvent.clear(field());
  await userEvent.type(field(), "/");
  expect(screen.getByRole("listbox", { name: "Commands" })).toBeInTheDocument();
});

it("don't save shows on an empty chat only", async () => {
  const api = await openAssistant();
  const dontSave = screen.getByRole("checkbox", { name: "Don't save this chat" });
  await userEvent.click(dontSave);
  expect(dontSave).toBeChecked();
  await userEvent.type(field(), "Hello{Enter}");
  expect(api.ask_assistant).toHaveBeenCalledWith(null, "meetings", "Hello", false, null, null);
  await screen.findByRole("heading", { level: 1, name: "Explain rank fusion" });
  expect(screen.queryByRole("checkbox", { name: "Don't save this chat" })).toBeNull();
  // a new chat starts kept again
  await userEvent.click(within(head()).getByRole("button", { name: "New chat" }));
  expect(await screen.findByRole("checkbox", { name: "Don't save this chat" })).not.toBeChecked();
});

it("the switch belongs to the chat, and the next question carries it", async () => {
  const api = await openChat({ chat: { ...CHAT, mode: "meetings" }, messages: [], meter: null });
  const meetings = screen.getByRole("radio", { name: "My meetings" });
  expect(screen.getByRole("radiogroup", { name: "Ask in" })).toBeInTheDocument();
  expect(meetings).toHaveAttribute("aria-checked", "true");
  meetings.focus();
  await userEvent.keyboard("{ArrowRight}"); // the arrow keys move between its sides
  expect(screen.getByRole("radio", { name: "General" })).toHaveAttribute("aria-checked", "true");
  expect(screen.getByRole("radio", { name: "General" })).toHaveFocus();
  expect(api.prepare_assistant).toHaveBeenLastCalledWith("general"); // the model warms for it
  await userEvent.type(field(), "Explain rank fusion{Enter}");
  expect(api.ask_assistant).toHaveBeenCalledWith("c1", "general", "Explain rank fusion", true, null, null);
  // a new chat starts on My meetings
  await userEvent.click(within(head()).getByRole("button", { name: "New chat" }));
  expect(await screen.findByRole("radio", { name: "My meetings" })).toHaveAttribute("aria-checked", "true");
});

it("says why a question was refused", async () => {
  const ask_assistant = vi
    .fn()
    .mockResolvedValueOnce({ ok: false, reason: "busy", busy_chat: { id: "c2", title: "Launch plan" } })
    .mockResolvedValueOnce({ ok: false, reason: "busy" })
    .mockResolvedValueOnce({ ok: false, reason: "recording" })
    .mockResolvedValueOnce({ ok: false, reason: "note" })
    .mockResolvedValueOnce({ ok: false, reason: "invalid" })
    .mockResolvedValueOnce({ ok: false, reason: "unknown" })
    .mockRejectedValueOnce(new Error("bridge gone"));
  await openAssistant({ ask_assistant });
  const said = [
    'Wait for the answer in "Launch plan", or stop it.',
    "Wait for the answer on the meeting's Ask tab, then ask again.",
    "You can ask once the recording ends.",
    "You can ask once the note is written.",
    "Type a question of up to 2,000 characters.",
    "That chat is gone.",
    "Wait for the answer on the meeting's Ask tab, then ask again.",
  ];
  for (const line of said) {
    await userEvent.type(field(), "Hello{Enter}");
    expect(await screen.findByText(line)).toBeInTheDocument();
    expect(field()).toHaveValue("Hello"); // kept, to ask again
    await userEvent.clear(field());
  }
});
