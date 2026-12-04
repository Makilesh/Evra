// The Assistant page as the owner reaches it: the window rendered whole, the page opened from the
// rail, a chat opened from the Chats list, and Python's events for an answer.
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import App from "@/App";
import { emit, setApiForTests, type ChatMessage, type EvraApi, type OpenChat } from "@/bridge";
import { CHAT, chatMessage, makeFakeApi } from "@/test/fakeApi";

/** Chat c1's question, as Python's view gives it. */
export const QUESTION = chatMessage({ id: "q1", role: "user", state: "sent", text: "Explain rank fusion" });

/** Chat c1's General answer, part written: the "writing" stage (seq 1), then "Reciprocal" (seq 2). */
export const STREAMING = chatMessage({ id: "a1", state: "streaming", stage: "writing", stages: [{ stage: "writing", count: null }], text: "Reciprocal", seq: 2 });

/** Chat c1 with an answer being written. */
export const WRITING: OpenChat = { chat: { ...CHAT, replying: true }, messages: [QUESTION, STREAMING], meter: null };

/** The window, opened on the Assistant from the rail: a new chat. */
export async function openAssistant(overrides: Partial<EvraApi> = {}): Promise<EvraApi> {
  const api = makeFakeApi(overrides);
  setApiForTests(api);
  render(<App />);
  await userEvent.click(await screen.findByRole("button", { name: "Assistant" }));
  await screen.findByRole("heading", { level: 1, name: "New chat" });
  return api;
}

/** The Assistant with `chat` listed, opened from the Chats list. */
export async function openChat(chat: OpenChat, overrides: Partial<EvraApi> = {}): Promise<EvraApi> {
  const api = await openAssistant({
    list_chats: vi.fn(async () => [chat.chat]),
    open_chat: vi.fn(async () => chat),
    ...overrides,
  });
  await userEvent.click(await chatRow(chat.chat.title));
  await screen.findByRole("heading", { level: 1, name: chat.chat.title });
  return api;
}

/** The Chats list. */
export const chatList = () => screen.getByRole("region", { name: "Chats" });

/** A chat's row in the Chats list, by its title. */
export const chatRow = (title: string) =>
  within(chatList()).findByRole("button", { name: (name) => name.startsWith(title) });

/** The box's field. */
export const field = () => screen.getByRole("textbox", { name: "Ask about your meetings, or anything" });

/** The page's head: the title, its line, the meter. */
export const head = () => screen.getByRole("heading", { level: 1 }).closest("header") as HTMLElement;

/** An exchange in the thread, by its question. */
export const exchange = (question: string) => screen.getByRole("region", { name: question });

/** Python sends the whole message (a stage, Stop, the stored outcome). */
export const updated = (message: ChatMessage) =>
  act(() => emit("assistant.updated", { chat_id: message.chat_id, message }));

/** Python sends the next piece of a General answer's text. */
export const delta = (seq: number, text: string, message_id = "a1", chat_id = "c1") =>
  act(() => emit("assistant.delta", { chat_id, message_id, seq, text, thinking: "" }));

/** Away to the Promises page and back: the Assistant opens again. */
export async function reopen() {
  await userEvent.click(screen.getByRole("button", { name: (name) => name.startsWith("Promises") }));
  await screen.findByRole("heading", { level: 1, name: "Open promises" });
  await userEvent.click(screen.getByRole("button", { name: "Assistant" }));
}
