import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "@/App";
import { setApiForTests, type ChatSummary, type OllamaStartReply, type OpenChat } from "@/bridge";
import { strings } from "@/strings";
import { CHAT, SETTINGS, TODAY, chatMessage, makeFakeApi } from "@/test/fakeApi";
import {
  QUESTION,
  WRITING,
  chatList,
  chatRow,
  delta,
  field,
  head,
  openAssistant,
  openChat,
  reopen,
} from "@/test/assistantPage";

// the page reads each date's year against the clock: pinned, it reads the same in any year
beforeEach(() => vi.setSystemTime(TODAY));
afterEach(() => {
  vi.useRealTimers();
  setApiForTests(null);
});

/** Chat c1's General answer, stored. */
const ANSWERED = chatMessage({ id: "a1", kind: "answer", state: "answered", text: "Reciprocal rank fusion merges rankings.", model: "gemma4:12b" });
const SETTLED: OpenChat = { chat: CHAT, messages: [QUESTION, ANSWERED], meter: null };

it("the rail and the chord open the Assistant", async () => {
  const api = makeFakeApi();
  setApiForTests(api);
  render(<App />);
  await screen.findByText("Launch moves to October 14."); // the window opens on the newest meeting
  const rail = screen.getByRole("button", { name: "Assistant" });
  expect(rail).not.toHaveAttribute("aria-current");
  // right under Promises, with its chord as Settings shows Ctrl ,
  const promises = screen.getByRole("button", { name: (name) => name.startsWith("Promises") });
  expect(promises.compareDocumentPosition(rail) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(within(rail).getByText("Ctrl J")).toHaveAttribute("aria-hidden", "true");

  await userEvent.click(rail);
  expect(screen.getByRole("heading", { level: 1, name: "New chat" })).toBeInTheDocument();
  expect(rail).toHaveAttribute("aria-current", "page");
  expect(api.prepare_assistant).toHaveBeenCalledWith("meetings"); // the model warms as it opens
  // the page reads the starters and the promises again as it opens
  await waitFor(() => expect(api.assistant_starters).toHaveBeenCalledTimes(2));
  await waitFor(() => expect(api.list_promises).toHaveBeenCalledTimes(2));

  await userEvent.click(screen.getByRole("button", { name: /^Weekly 1:1/ }));
  expect(await screen.findByText("Launch moves to October 14.")).toBeInTheDocument();
  await userEvent.keyboard("{Control>}j{/Control}");
  expect(screen.getByRole("heading", { level: 1, name: "New chat" })).toBeInTheDocument();
  expect(rail).toHaveAttribute("aria-current", "page");
});

it("names a new chat New chat, and renames a chat in place", async () => {
  const api = await openAssistant({ list_chats: vi.fn(async () => [CHAT]), open_chat: vi.fn(async () => SETTLED) });
  expect(within(head()).queryByRole("button", { name: "Rename chat" })).toBeNull(); // no pencil, no line
  expect(within(head()).queryByRole("button", { name: "Delete chat" })).toBeNull();

  await userEvent.click(await chatRow("Explain rank fusion"));
  await screen.findByRole("heading", { level: 1, name: "Explain rank fusion" });
  expect(head()).toHaveTextContent("Delete chat");
  await userEvent.click(within(head()).getByRole("button", { name: "Rename chat" }));
  const input = screen.getByRole("textbox", { name: "Chat title" });
  await userEvent.clear(input);
  await userEvent.type(input, "Rank fusion{Enter}");
  expect(api.rename_chat).toHaveBeenCalledWith("c1", "Rank fusion");
  expect(within(head()).getByRole("button", { name: "Rename chat" })).toHaveFocus();
});

it("deletes the open chat after five seconds, with Undo, then opens a new chat", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const api = await openChat({ ...SETTLED, chat: { ...CHAT, saved: false } });
  expect(head()).toHaveTextContent("Not saved");
  await userEvent.click(within(head()).getByRole("button", { name: "Delete chat" }));
  expect(within(head()).getByText("Deleted")).toBeInTheDocument();
  expect(screen.queryByRole("textbox", { name: "Ask about your meetings, or anything" })).toBeNull(); // the box steps aside
  await userEvent.click(within(head()).getByRole("button", { name: "Undo" }));
  expect(within(head()).getByRole("button", { name: "Delete chat" })).toBeInTheDocument();
  expect(field()).toBeInTheDocument();

  await userEvent.click(within(head()).getByRole("button", { name: "Delete chat" }));
  await act(() => vi.advanceTimersByTimeAsync(5_000));
  expect(api.delete_chat).toHaveBeenCalledWith("c1");
  expect(await screen.findByRole("heading", { level: 1, name: "New chat" })).toBeInTheDocument();
});

it("the meter offers a new chat with a summary", async () => {
  const next: ChatSummary = { ...CHAT, id: "c2", title: "Explain rank fusion (continued)" };
  const open_chat = vi.fn(async (id: string) =>
    id === "c2" ? { chat: next, messages: [], meter: 0.9 } : { ...SETTLED, meter: 0.86 },
  );
  const continue_chat = vi.fn(async () => ({ ok: true, chat: next }));
  await openChat({ ...SETTLED, meter: 0.86 }, { open_chat, continue_chat });
  expect(head()).toHaveTextContent("This chat is long, so Evra keeps a summary of its start.");
  expect(head().querySelector("[data-meter-fill]")).toHaveStyle({ width: "86%" });

  await userEvent.click(within(head()).getByRole("button", { name: "Start a new chat with a summary" }));
  expect(continue_chat).toHaveBeenCalledWith("c1");
  expect(await screen.findByRole("heading", { level: 1, name: "Explain rank fusion (continued)" })).toBeInTheDocument();
});

it("shows no meter on a chat with room to spare", async () => {
  await openChat(SETTLED);
  expect(head()).not.toHaveTextContent("This chat is long");
  expect(within(head()).queryByRole("button", { name: "Start a new chat with a summary" })).toBeNull();
});

it("opening another chat keeps the reply running", async () => {
  const other: ChatSummary = { ...CHAT, id: "c2", title: "Launch plan", mode: "meetings" };
  const open_chat = vi.fn(async (id: string) => (id === "c2" ? { chat: other, messages: [], meter: null } : WRITING));
  const api = await openChat(WRITING, { list_chats: vi.fn(async () => [WRITING.chat, other]), open_chat });
  expect(screen.getByText("Reciprocal")).toBeInTheDocument();

  await userEvent.click(await chatRow("Launch plan"));
  await screen.findByRole("heading", { level: 1, name: "Launch plan" });
  delta(3, " rank"); // the first chat's answer goes on meanwhile
  expect(screen.queryByText(/Reciprocal/)).toBeNull();
  expect(await chatRow("Explain rank fusion")).toHaveTextContent("Writing…"); // its pip, read out

  await reopen(); // another page, and back
  await userEvent.click(await chatRow("Explain rank fusion"));
  expect(await screen.findByText("Reciprocal rank")).toBeInTheDocument();
  expect(api.stop_reply).not.toHaveBeenCalled();
});

it("lists the chats by the day they were last used", async () => {
  const today = new Date();
  today.setHours(9, 12, 0, 0);
  const chats: ChatSummary[] = [
    { ...CHAT, id: "c3", title: "Self-review", updated_at: today.getTime(), saved: false },
    { ...CHAT, id: "c2", title: "Hiring across my 1:1s", updated_at: today.getTime() - 60_000, mode: "meetings" },
    CHAT,
  ];
  await openAssistant({ list_chats: vi.fn(async () => chats) });
  const list = chatList();
  expect(await within(list).findByRole("region", { name: "Today" })).toBeInTheDocument();
  expect(within(list).getByRole("region", { name: "Mon 30 Nov" })).toBeInTheDocument();
  expect(await chatRow("Self-review")).toHaveTextContent("09:12 · General · Not saved");
  expect(await chatRow("Hiring across my 1:1s")).toHaveTextContent(/^Hiring across my 1:1s09:11$/);
  expect(await chatRow("Explain rank fusion")).toHaveTextContent("16:40 · General");
});

it("says when there are no chats yet", async () => {
  await openAssistant();
  expect(await within(chatList()).findByText("No chats yet.")).toBeInTheDocument();
});

it("opens the Chats panel on the open chat, and Escape closes it back to Chats", async () => {
  const api = await openChat(SETTLED);
  const toggle = within(head()).getByRole("button", { name: "Chats" });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  await userEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  expect(await chatRow("Explain rank fusion")).toHaveFocus();
  await userEvent.keyboard("{Escape}");
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(toggle).toHaveFocus();
  // a chosen chat closes it too, without reading the open chat again
  await userEvent.click(toggle);
  await userEvent.click(await chatRow("Explain rank fusion"));
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(toggle).toHaveFocus();
  expect(api.open_chat).toHaveBeenCalledTimes(1); // the hook keeps the open chat current
});

it("starts a new chat from the head, the focus in the box", async () => {
  await openChat(SETTLED);
  await userEvent.click(within(head()).getByRole("button", { name: "New chat" }));
  expect(await screen.findByRole("heading", { level: 1, name: "New chat" })).toBeInTheDocument();
  expect(field()).toHaveFocus();
});

it("New chat on a new chat moves the focus to the box once, not at a later render", async () => {
  await openAssistant();
  const toggle = within(head()).getByRole("button", { name: "Chats" });
  await userEvent.click(within(head()).getByRole("button", { name: "New chat" }));
  await userEvent.click(toggle); // the panel opens on its New chat: there is no open chat's row
  expect(within(chatList()).getByRole("button", { name: "New chat" })).toHaveFocus();
  await userEvent.keyboard("{Escape}");
  expect(toggle).toHaveFocus();
  // and New chat from the panel, on a new chat, still puts the focus in the box
  await userEvent.click(toggle);
  await userEvent.click(within(chatList()).getByRole("button", { name: "New chat" }));
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(field()).toHaveFocus();
});

it("starts the owner's Ollama as the page opens, then warms the model", async () => {
  let started: (reply: OllamaStartReply) => void = () => {};
  const api = await openAssistant({
    get_settings: vi.fn(async () => ({ ...SETTINGS, ollama_app: true })),
    start_ollama: vi.fn(() => new Promise<OllamaStartReply>((resolve) => (started = resolve))),
  });
  await waitFor(() => expect(api.start_ollama).toHaveBeenCalledTimes(1));
  expect(screen.getByText("Starting Ollama…")).toBeInTheDocument();
  expect(api.prepare_assistant).not.toHaveBeenCalled(); // it would only fail
  await act(async () => started({ ok: true, result: "started" }));
  expect(api.prepare_assistant).toHaveBeenCalledWith("meetings");
  expect(screen.queryByText("Starting Ollama…")).toBeNull();
});

it("never starts an Ollama Evra can't start", async () => {
  const api = await openAssistant();
  await waitFor(() => expect(api.prepare_assistant).toHaveBeenCalledWith("meetings"));
  expect(api.start_ollama).not.toHaveBeenCalled();
});

it("General's empty state points to Settings while Web answers is off, and says nothing once it is on", async () => {
  await openAssistant();
  expect(screen.queryByText(strings.webAnswersOffHint)).toBeNull(); // My meetings never looks anything up
  await userEvent.click(screen.getByRole("radio", { name: "General" }));
  expect(screen.getByText(strings.webAnswersOffHint)).toBeInTheDocument();
});

it("General's off-hint waits for settings, so it never flashes while they load", async () => {
  let loaded: (s: typeof SETTINGS) => void = () => {};
  await openAssistant({ get_settings: vi.fn(() => new Promise<typeof SETTINGS>((resolve) => (loaded = resolve))) });
  await userEvent.click(screen.getByRole("radio", { name: "General" }));
  expect(screen.queryByText(strings.webAnswersOffHint)).toBeNull();
  await act(async () => loaded({ ...SETTINGS, web_answers: false }));
  expect(screen.getByText(strings.webAnswersOffHint)).toBeInTheDocument();
});

it("the claim holds for either setting until settings load, then follows Web answers", async () => {
  let loaded: (s: typeof SETTINGS) => void = () => {};
  await openAssistant({ get_settings: vi.fn(() => new Promise<typeof SETTINGS>((resolve) => (loaded = resolve))) });
  expect(screen.getByText("Your meetings stay on this PC")).toBeInTheDocument();
  await act(async () => loaded({ ...SETTINGS, web_answers: false }));
  expect(screen.getByText("Everything stays on this PC")).toBeInTheDocument();
});

it("with Web answers on, General's empty state has no hint and the claim says only meetings stay here", async () => {
  await openAssistant({ get_settings: vi.fn(async () => ({ ...SETTINGS, web_answers: true })) });
  await userEvent.click(screen.getByRole("radio", { name: "General" }));
  expect(screen.queryByText(strings.webAnswersOffHint)).toBeNull();
  expect(await screen.findByText("Your meetings stay on this PC")).toBeInTheDocument();
  expect(screen.queryByText("Everything stays on this PC")).toBeNull();
});
