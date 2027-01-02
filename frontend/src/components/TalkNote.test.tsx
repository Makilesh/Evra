// The note of a talk, from its chat: offered, written, refused, opened again; and a talk's own page.
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import type { MeetingDetail, OpenChat } from "@/bridge";
import { CHAT, chatMessage } from "@/test/fakeApi";
import { head, openChat, QUESTION } from "@/test/assistantPage";

const SAID = { ...QUESTION, spoken: true };
const ANSWER = chatMessage({ id: "a1", kind: "answer", state: "answered", text: "Hi.", spoken: true });
const TALKED: OpenChat = { chat: { ...CHAT, saved: true }, messages: [SAID, ANSWER], meter: null, note_id: null };
const MEETING = { id: "m9", title: "Talk about the launch", started_at: 1_798_900_000_000, duration_ms: 720_000, state: "done", has_note: true, with_name: null, talk: true };
const PAGE: MeetingDetail = { meeting: MEETING, utterances: [], note: null, notes: [], questions: [] } as unknown as MeetingDetail;

it("writes the note of a talk and opens its page, with no one to name", async () => {
  const write_chat_note = vi.fn(async () => ({ ok: true, meeting_id: "m9" }));
  await openChat(TALKED, { write_chat_note, get_meeting: vi.fn(async () => PAGE) });
  await userEvent.click(within(head()).getByRole("button", { name: "Write the note" }));
  expect(write_chat_note).toHaveBeenCalledWith("c1");
  await screen.findByRole("heading", { level: 1, name: "Talk about the launch" });
  expect(screen.getByText(/12 min · Talk$/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Add who it was with" })).toBeNull();
});

it("says so when the note can't be written now", async () => {
  await openChat(TALKED, { write_chat_note: vi.fn(async () => ({ ok: false })) });
  await userEvent.click(within(head()).getByRole("button", { name: "Write the note" }));
  expect(await screen.findByText(/The note can't be written right now/)).toBeVisible();
});

it("opens a note that is written, or writes it again", async () => {
  await openChat({ ...TALKED, note_id: "m9" }, { get_meeting: vi.fn(async () => PAGE) });
  expect(within(head()).getByRole("button", { name: "Update the note" })).toBeVisible();
  await userEvent.click(within(head()).getByRole("button", { name: "Open the note" }));
  await screen.findByRole("heading", { level: 1, name: "Talk about the launch" });
});

it.each([
  ["a typed chat", { ...TALKED, messages: [QUESTION, ANSWER] }],
  ["a chat that is not saved", { ...TALKED, chat: { ...CHAT, saved: false } }],
])("offers no note of %s", async (_, chat) => {
  await openChat(chat);
  expect(screen.queryByRole("button", { name: "Write the note" })).toBeNull();
});
