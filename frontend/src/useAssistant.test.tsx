import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import {
  emit,
  setApiForTests,
  type AssistantReply,
  type ChatMessage,
  type ChatSummary,
  type EvraApi,
  type OpenChat,
  type Starters,
} from "@/bridge";
import { CHAT, STARTERS, chatMessage, makeFakeApi } from "@/test/fakeApi";
import { useAssistant } from "@/useAssistant";

afterEach(() => {
  vi.useRealTimers();
  setApiForTests(null);
});

const QUESTION = chatMessage({ id: "q1", role: "user", state: "sent", text: "Explain rank fusion" });
/** Chat c1's answer, part written. */
const STREAMING = chatMessage({ id: "a1", kind: "answer", state: "streaming", stage: "writing", text: "Reciprocal" });
const OPEN: OpenChat = { chat: CHAT, messages: [QUESTION, STREAMING], meter: null };

/** A bridge call that waits until the test answers it. */
function held<T>() {
  let answer: (value: T) => void = () => {};
  const promise = new Promise<T>((resolve) => {
    answer = resolve;
  });
  return { promise, answer };
}

function mounted(overrides: Partial<EvraApi> = {}) {
  const api = makeFakeApi(overrides);
  setApiForTests(api);
  return { api, result: renderHook(() => useAssistant()).result };
}

type Hook = ReturnType<typeof mounted>["result"];

/** The reads made as it mounts have landed: the chats and the starters. */
async function settled(result: Hook) {
  await waitFor(() => expect(result.current.chats).not.toBeNull());
  await waitFor(() => expect(result.current.starters).not.toBeNull());
}

/** Mounted, with chat c1 open (OPEN, unless `open_chat` says otherwise). */
async function opened(overrides: Partial<EvraApi> = {}) {
  const { api, result } = mounted({ open_chat: vi.fn(async () => OPEN), ...overrides });
  await settled(result);
  await act(() => result.current.openChat("c1"));
  return { api, result };
}

const shown = (result: Hook, id = "a1") => result.current.open?.messages.find((m) => m.id === id);
const delta = (text: string, message_id = "a1", chat_id = "c1") =>
  emit("assistant.delta", { chat_id, message_id, text, thinking: "" });
const updated = (message: ChatMessage) => emit("assistant.updated", { chat_id: message.chat_id, message });
const asked = (chat: ChatSummary, question: ChatMessage, answer: ChatMessage): AssistantReply => ({
  ok: true,
  chat,
  question,
  answer,
});

it("a delta appends to its message", async () => {
  const { result } = await opened();
  act(() => {
    delta(" rank");
    delta(" fusion");
  });
  expect(shown(result)).toEqual({ ...STREAMING, text: "Reciprocal rank fusion" });
});

it("deltas for another chat leave the open one alone", async () => {
  const { result } = await opened();
  const before = result.current.open;
  act(() => {
    updated(chatMessage({ id: "b1", chat_id: "c2", state: "streaming", text: "Else" }));
    delta("where", "b1", "c2");
    delta("Unheard", "b2", "c2");
  });
  expect(result.current.open).toBe(before);
});

it("an early delta waits for its message", async () => {
  const reply = held<AssistantReply>();
  const { api, result } = mounted({ ask_assistant: vi.fn(() => reply.promise) });
  await settled(result);
  let asking: Promise<unknown> = Promise.resolve();
  act(() => {
    asking = result.current.ask("Explain rank fusion", { mode: "general", save: true });
  });
  act(() => {
    delta("Reciprocal");
    delta(" rank");
  });
  await act(async () => {
    reply.answer(asked({ ...CHAT, replying: true }, QUESTION, chatMessage({ id: "a1" })));
    await asking;
  });
  expect(api.ask_assistant).toHaveBeenCalledWith(null, "general", "Explain rank fusion", true, null, null);
  expect(result.current.open?.chat).toEqual({ ...CHAT, replying: true });
  expect(result.current.open?.messages.map((m) => [m.id, m.state, m.text])).toEqual([
    ["q1", "sent", "Explain rank fusion"],
    ["a1", "asking", "Reciprocal rank"],
  ]);
});

it("a question carries its preset and person, and its new chat then leads the list", async () => {
  const list_chats = vi.fn(async (): Promise<ChatSummary[]> => []);
  const { api, result } = mounted({ list_chats });
  await settled(result);
  list_chats.mockResolvedValue([{ ...CHAT, replying: true }]);
  const options = { mode: "meetings" as const, save: false, preset: "catch_up" as const, personId: "p1" };
  await act(async () => void (await result.current.ask("Catch me up on Priya", options)));
  expect(api.ask_assistant).toHaveBeenCalledWith(null, "meetings", "Catch me up on Priya", false, "catch_up", "p1");
  await waitFor(() => expect(result.current.chats).toEqual([{ ...CHAT, replying: true }]));
});

it("an answer heard before its ask reply keeps what it heard", async () => {
  const reply = held<AssistantReply>();
  const { result } = mounted({ ask_assistant: vi.fn(() => reply.promise) });
  await settled(result);
  let asking: Promise<unknown> = Promise.resolve();
  act(() => {
    asking = result.current.ask("Explain rank fusion", { mode: "general", save: false });
  });
  act(() => {
    updated({ ...STREAMING, text: "" }); // Python sends the stage first, then the text
    delta("Reciprocal");
  });
  await act(async () => {
    reply.answer(asked({ ...CHAT, replying: true }, QUESTION, chatMessage({ id: "a1" })));
    await asking;
  });
  expect(shown(result)).toEqual(STREAMING);
});

it("a settled copy beats a streaming one", async () => {
  const { result } = await opened();
  const answered = { ...STREAMING, state: "answered" as const, stage: null, text: "Reciprocal rank fusion.", model: "gemma4:12b" };
  act(() => updated(answered));
  act(() => {
    updated({ ...STREAMING, text: "Reciprocal rank" }); // sent before the outcome, heard after it
    delta(" fus"); // late: the answer is over
  });
  expect(shown(result)).toEqual(answered);
});

it("a final event beats a later stale snapshot", async () => {
  const snapshot = held<OpenChat | null>();
  const { result } = mounted({ open_chat: vi.fn(() => snapshot.promise) });
  await settled(result);
  let opening: Promise<void> = Promise.resolve();
  act(() => {
    opening = result.current.openChat("c1");
  });
  const answered = { ...STREAMING, state: "answered" as const, stage: null, text: "Reciprocal rank fusion." };
  act(() => updated(answered));
  await act(async () => {
    snapshot.answer(OPEN); // read just before the outcome was stored
    await opening;
  });
  expect(result.current.open).toEqual({ ...OPEN, messages: [QUESTION, answered] });
});

it("a snapshot read before a question keeps it", async () => {
  const snapshot = held<OpenChat | null>();
  const empty: OpenChat = { ...OPEN, messages: [] };
  const open_chat = vi.fn().mockResolvedValueOnce(empty).mockReturnValueOnce(snapshot.promise);
  const { result } = await opened({ open_chat });
  let opening: Promise<void> = Promise.resolve();
  act(() => {
    opening = result.current.openChat("c1"); // read again, before the question is stored
  });
  await act(async () => void (await result.current.ask("Explain rank fusion", { mode: "general", save: true })));
  await act(async () => {
    snapshot.answer(empty);
    await opening;
  });
  expect(result.current.open?.messages.map((m) => m.id)).toEqual(["q1", "a1"]);
});

it("of two chats opened, the later stays when the earlier answers last", async () => {
  const earlier = held<OpenChat | null>();
  const later: OpenChat = { chat: { ...CHAT, id: "c2", title: "Launch plan" }, messages: [], meter: null };
  const { result } = mounted({ open_chat: vi.fn().mockReturnValueOnce(earlier.promise).mockResolvedValueOnce(later) });
  await settled(result);
  let opening: Promise<void> = Promise.resolve();
  act(() => {
    opening = result.current.openChat("c1");
  });
  await act(() => result.current.openChat("c2"));
  await act(async () => {
    earlier.answer(OPEN);
    await opening;
  });
  expect(result.current.open).toEqual(later);
});

it("a chat that is gone opens as a new chat", async () => {
  const { api, result } = await opened({ open_chat: vi.fn().mockResolvedValueOnce(OPEN).mockResolvedValueOnce(null) });
  await act(() => result.current.openChat("c9"));
  expect(result.current.open).toBeNull();
  await act(async () => void (await result.current.ask("Hello", { mode: "general", save: true })));
  expect(api.ask_assistant).toHaveBeenLastCalledWith(null, "general", "Hello", true, null, null);
});

it("an ask reply for a chat left meanwhile stays out of the one shown", async () => {
  const reply = held<AssistantReply>();
  const { result } = await opened({ ask_assistant: vi.fn(() => reply.promise) });
  let asking: Promise<unknown> = Promise.resolve();
  act(() => {
    asking = result.current.ask("And the budget?", { mode: "meetings", save: true });
  });
  await act(() => result.current.openChat(null)); // a new chat, while Python takes the question
  await act(async () => {
    reply.answer(asked(CHAT, chatMessage({ id: "q2", role: "user", state: "sent" }), chatMessage({ id: "a2" })));
    await asking;
  });
  expect(result.current.open).toBeNull();
});

it("busy names the replying chat", async () => {
  const ask_assistant = vi
    .fn()
    .mockResolvedValueOnce({ ok: false, reason: "busy", busy_chat: { id: "c2", title: "Launch plan" } })
    .mockResolvedValueOnce({ ok: false, reason: "busy" });
  const { result } = await opened({ ask_assistant });
  let refused: unknown;
  await act(async () => {
    refused = await result.current.ask("And the budget?", { mode: "meetings", save: true });
  });
  expect(refused).toEqual({ reason: "busy", busyChat: { id: "c2", title: "Launch plan" } });
  expect(ask_assistant).toHaveBeenCalledWith("c1", "meetings", "And the budget?", true, null, null);
  // the Ask tab's question holds the slot: no chat to name
  await act(async () => {
    refused = await result.current.ask("And the budget?", { mode: "meetings", save: true });
  });
  expect(refused).toEqual({ reason: "busy" });
  expect(result.current.open).toEqual(OPEN);
});

it("stop marks the answer stopped at once", async () => {
  const stop_reply = vi.fn(() => new Promise<{ ok: boolean }>(() => {})); // Python has not answered
  const { result } = await opened({ stop_reply });
  act(() => result.current.stop("a1"));
  expect(shown(result)).toEqual({ ...STREAMING, state: "stopped", reason: "stopped", stage: null });
  await waitFor(() => expect(stop_reply).toHaveBeenCalledWith("a1"));
  // Stop came as the answer was stored: the stored copy settles it, and Stop leaves it be
  const answered = { ...STREAMING, state: "answered" as const, stage: null, text: "Reciprocal rank fusion." };
  act(() => updated(answered));
  expect(shown(result)).toEqual(answered);
  act(() => result.current.stop("a1"));
  expect(shown(result)).toEqual(answered);
});

it("regenerate writes the answer anew in its place; a refusal leaves it as it was", async () => {
  const answered = { ...STREAMING, state: "answered" as const, stage: null, text: "A long answer." };
  const reply = held<AssistantReply>();
  const regenerate = vi.fn().mockReturnValueOnce(reply.promise).mockResolvedValueOnce({ ok: false, reason: "busy" });
  const { result } = await opened({ open_chat: vi.fn(async () => ({ ...OPEN, messages: [QUESTION, answered] })), regenerate });
  let asking: Promise<unknown> = Promise.resolve();
  act(() => {
    asking = result.current.regenerate("a1", "shorter");
  });
  expect(shown(result)).toMatchObject({ state: "asking", text: "", stage: null }); // at once
  act(() => {
    updated({ ...answered, state: "streaming", stage: "writing", text: "" }); // before the reply lands
    delta("Short.");
  });
  await act(async () => {
    reply.answer(asked({ ...CHAT, replying: true }, QUESTION, { ...answered, state: "asking", text: "" }));
    await asking;
  });
  expect(regenerate).toHaveBeenCalledWith("a1", "shorter");
  expect(result.current.open?.messages.map((m) => [m.id, m.state, m.text])).toEqual([
    ["q1", "sent", "Explain rank fusion"],
    ["a1", "streaming", "Short."],
  ]);
  const short = { ...answered, text: "Short." };
  act(() => updated(short));
  let refused: unknown;
  await act(async () => {
    refused = await result.current.regenerate("a1", "longer");
  });
  expect(refused).toEqual({ reason: "busy" });
  expect(shown(result)).toEqual(short);
});

it("a choice asks a new question in its chat", async () => {
  const q2 = chatMessage({ id: "q2", role: "user", mode: "meetings", state: "sent", text: "Priya" });
  const a2 = chatMessage({ id: "a2", mode: "meetings" });
  const choose = vi.fn(async () => asked({ ...CHAT, mode: "meetings", replying: true }, q2, a2));
  const { result } = await opened({ choose, open_chat: vi.fn(async () => ({ ...OPEN, meter: 0.8 })) });
  let refused: unknown = "not yet";
  await act(async () => {
    refused = await result.current.choose("a1", "choice", 0, "Priya");
  });
  expect(refused).toBeNull();
  expect(choose).toHaveBeenCalledWith("a1", "choice", 0, "Priya");
  expect(result.current.open?.messages.map((m) => m.id)).toEqual(["q1", "a1", "q2", "a2"]);
  expect(result.current.open?.chat.mode).toBe("meetings");
  expect(result.current.open?.meter).toBe(0.8); // the chat's summary is as long as it was
});

it("a proposed title reaches the open chat", async () => {
  const list_chats = vi.fn(async () => [{ ...CHAT, replying: true }]);
  const { result } = await opened({ list_chats, open_chat: vi.fn(async () => ({ ...OPEN, chat: { ...CHAT, replying: true } })) });
  list_chats.mockResolvedValue([{ ...CHAT, title: "Rank fusion", replying: false }]);
  act(() => emit("chats.changed", {}));
  await waitFor(() => expect(result.current.open?.chat).toEqual({ ...CHAT, title: "Rank fusion", replying: false }));
  expect(result.current.chats).toEqual([{ ...CHAT, title: "Rank fusion", replying: false }]);
});

it("an older listing that answers last is dropped", async () => {
  const listings: ((chats: ChatSummary[]) => void)[] = [];
  const list_chats = vi.fn(() => new Promise<ChatSummary[]>((resolve) => listings.push(resolve)));
  const { result } = mounted({ list_chats });
  await waitFor(() => expect(list_chats).toHaveBeenCalledTimes(1));
  act(() => emit("chats.changed", {}));
  await waitFor(() => expect(list_chats).toHaveBeenCalledTimes(2));
  await act(async () => listings[1]([CHAT]));
  await act(async () => listings[0]([{ ...CHAT, replying: true }]));
  expect(result.current.chats).toEqual([CHAT]);
});

it("rename lists the chats again, and says when it was refused", async () => {
  const list_chats = vi.fn(async () => [CHAT]);
  const rename_chat = vi.fn().mockResolvedValueOnce({ ok: true }).mockResolvedValueOnce({ ok: false, reason: "invalid" });
  const { result } = await opened({ list_chats, rename_chat });
  list_chats.mockResolvedValue([{ ...CHAT, title: "Fusion" }]);
  let saved = false;
  await act(async () => {
    saved = await result.current.rename("c1", "Fusion");
  });
  expect(saved).toBe(true);
  expect(rename_chat).toHaveBeenCalledWith("c1", "Fusion");
  await waitFor(() => expect(result.current.open?.chat.title).toBe("Fusion"));
  await act(async () => {
    saved = await result.current.rename("c1", " ");
  });
  expect(saved).toBe(false);
});

it("remove holds five seconds, then deletes; Undo keeps it", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const other: ChatSummary = { ...CHAT, id: "c2", title: "Launch plan" };
  let listed = [CHAT, other];
  const delete_chat = vi.fn(async (id: string) => {
    listed = listed.filter((chat) => chat.id !== id);
    return { ok: true };
  });
  const { result } = await opened({ list_chats: vi.fn(async () => listed), delete_chat });
  expect(result.current.chats).toEqual([CHAT, other]);
  act(() => {
    result.current.remove("c2");
    result.current.remove("c2"); // a second press holds it once
  });
  expect(result.current.removing).toEqual(["c2"]);
  await act(() => vi.advanceTimersByTimeAsync(4_900));
  act(() => result.current.undoRemove("c2"));
  expect(result.current.removing).toEqual([]);
  await act(() => vi.advanceTimersByTimeAsync(1_000));
  expect(delete_chat).not.toHaveBeenCalled();
  expect(result.current.chats).toEqual([CHAT, other]);
  // held again, it goes once its five seconds are over
  act(() => result.current.remove("c2"));
  await act(() => vi.advanceTimersByTimeAsync(5_000));
  expect(delete_chat).toHaveBeenCalledWith("c2");
  expect(result.current.removing).toEqual([]);
  await waitFor(() => expect(result.current.chats).toEqual([CHAT]));
  // the open chat stays shown, held, for its five seconds; then a new chat
  act(() => result.current.remove("c1"));
  await act(() => vi.advanceTimersByTimeAsync(4_900));
  expect(result.current.removing).toEqual(["c1"]);
  expect(result.current.open?.chat.id).toBe("c1");
  await act(() => vi.advanceTimersByTimeAsync(100));
  expect(delete_chat).toHaveBeenLastCalledWith("c1");
  expect(result.current.open).toBeNull();
  await waitFor(() => expect(result.current.chats).toEqual([]));
});

it("continue opens the new chat, with its summary's meter", async () => {
  const next: ChatSummary = { ...CHAT, id: "c2", title: "Explain rank fusion (continued)" };
  const open_chat = vi.fn(async (id: string) => (id === "c2" ? { chat: next, messages: [], meter: 0.9 } : OPEN));
  const continue_chat = vi.fn(async () => ({ ok: true, chat: next }));
  const { result } = await opened({ open_chat, continue_chat });
  await act(() => result.current.continueChat("c1"));
  expect(continue_chat).toHaveBeenCalledWith("c1");
  expect(result.current.open).toEqual({ chat: next, messages: [], meter: 0.9 });
});

it("reads the starters as it mounts and when asked again; a reply without them is none", async () => {
  const assistant_starters = vi.fn(async (): Promise<Starters | Record<string, never>> => STARTERS);
  const { result } = mounted({ assistant_starters });
  await waitFor(() => expect(result.current.starters).toEqual(STARTERS));
  assistant_starters.mockResolvedValue({});
  act(() => result.current.readStarters());
  await waitFor(() => expect(result.current.starters).toBeNull());
  expect(assistant_starters).toHaveBeenCalledTimes(2);
});

it("prepare warms the model for the mode, and a failed warm-up stays quiet", async () => {
  const prepare_assistant = vi.fn().mockRejectedValueOnce(new Error("gone")).mockResolvedValueOnce({ ok: true });
  const { result } = mounted({ prepare_assistant });
  await settled(result);
  act(() => {
    result.current.prepare("general");
    result.current.prepare("meetings");
  });
  await waitFor(() => expect(prepare_assistant).toHaveBeenCalledTimes(2));
  expect(prepare_assistant.mock.calls).toEqual([["general"], ["meetings"]]);
});
