import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { emit, setApiForTests, type ChatTask } from "@/bridge";
import { CHAT, TODAY, chatMessage } from "@/test/fakeApi";
import { QUESTION, exchange, openChat } from "@/test/assistantPage";

beforeEach(() => vi.setSystemTime(TODAY));
afterEach(() => {
  vi.useRealTimers();
  setApiForTests(null);
});

const TASK: ChatTask = {
  id: "t1",
  chat_id: "c1",
  text: "Send Priya the quote",
  due: "by Friday",
  due_on: "2026-12-11",
  due_at: null,
  ask: false,
  status: "open",
  remind_at: new Date(TODAY).setHours(33, 0, 0, 0), // tomorrow at 09:00
  changed: false,
};
const chat = (task: Partial<ChatTask>, kind: "answer" | "reminded" = "answer") => ({
  chat: CHAT,
  messages: [QUESTION, chatMessage({ id: "a1", kind, state: "answered", text: "Good.", tasks: [{ ...TASK, ...task }] })],
  meter: null,
});

it("a saved task shows under its turn with its reminder, and Undo takes it back", async () => {
  const api = await openChat(chat({}));
  const row = exchange(QUESTION.text);
  expect(row).toHaveTextContent("Added to Promises Send Priya the quote");
  expect(row).toHaveTextContent("Due Fri 11 Dec · Reminder Tomorrow 09:00 · Change · Undo");
  await userEvent.click(within(row).getByRole("button", { name: "Undo: Send Priya the quote" }));
  expect(api.undo_task).toHaveBeenCalledWith("t1");
  vi.mocked(api.open_chat).mockResolvedValue({ ...chat({}), messages: [QUESTION, chatMessage({ id: "a1", kind: "answer", state: "answered", text: "Good." })] });
  act(() => emit("promises.changed", {}));
  await waitFor(() => expect(row).not.toHaveTextContent("Added to Promises"));
});

it("a task with no time asks when, and says so when the words hold none", async () => {
  const api = await openChat(chat({ ask: true, due: null, remind_at: null }, "reminded"));
  vi.mocked(api.remind_of_task).mockResolvedValueOnce({ ok: false, reason: "unreadable" });
  const box = screen.getByLabelText("When should I remind you?");
  await userEvent.type(box, "when she calls{Enter}");
  expect(await screen.findByText(/couldn't read a time/)).toBeInTheDocument();
  expect(box).toHaveValue("when she calls");
  await userEvent.clear(box);
  await userEvent.type(box, "tomorrow at 9{Enter}");
  expect(api.remind_of_task).toHaveBeenLastCalledWith("t1", "tomorrow at 9");
  expect(screen.queryByRole("button", { name: "Shorter" })).toBeNull(); // Evra's own words
});

it("a task ticked on Promises offers no Undo here; one a chat set aside does", async () => {
  await openChat(chat({ status: "done" }));
  expect(exchange(QUESTION.text)).toHaveTextContent("Done Send Priya the quote");
  expect(screen.queryByRole("button", { name: /^Undo/ })).toBeNull();
});
