import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { emit, setApiForTests, type EvraApi, type TalkReply, type TalkState } from "@/bridge";
import { CHAT, makeFakeApi, talkState } from "@/test/fakeApi";
import { useTalk } from "@/useTalk";

afterEach(() => {
  vi.useRealTimers();
  setApiForTests(null);
});

const OVER = talkState({ state: "ended", ended: "owner" });

/** The hook, and Python's talk as `talk_state` answers it. */
function mounted(overrides: Partial<EvraApi> = {}, first: TalkState | null = null) {
  const python = { state: first };
  const api = makeFakeApi({ talk_state: vi.fn(async () => python.state), ...overrides });
  setApiForTests(api);
  const { result } = renderHook(() => useTalk());
  /** Python's state changes, and it says so. */
  const tell = (state: TalkState) =>
    act(async () => {
      python.state = state;
      emit("talk.state", state);
    });
  /** An event alone: late, or lost on the way. */
  const event = (state: TalkState) => act(async () => emit("talk.state", state));
  return { api, result, python, tell, event };
}

function held<T>() {
  let answer: (value: T) => void = () => {};
  const promise = new Promise<T>((resolve) => {
    answer = resolve;
  });
  return { promise, answer };
}

it("never starts a talk by itself, and shows one that runs", async () => {
  const { api, result } = mounted({}, talkState({ state: "speaking" }));
  await waitFor(() => expect(result.current.state?.state).toBe("speaking"));
  expect(api.talk_start).not.toHaveBeenCalled();
});

it("a talk that was over before the window opened is not news", async () => {
  const { api, result, event } = mounted({}, OVER);
  await waitFor(() => expect(api.talk_state).toHaveBeenCalled());
  await event(OVER);
  expect(result.current.state).toBeNull();
  expect(result.current.over).toBeNull();
});

it("an answer to talk_state older than an event is dropped", async () => {
  const reading = held<TalkState | null>();
  const { result, event } = mounted({ talk_state: vi.fn(async () => talkState({ state: "thinking" })).mockImplementationOnce(() => reading.promise as Promise<TalkState>) });
  await event(talkState({ state: "thinking" }));
  await act(async () => reading.answer(talkState({ state: "listening" })));
  expect(result.current.state?.state).toBe("thinking");
});

it("shows what is told before talk_start answers", async () => {
  const reply = held<TalkReply>();
  const { api, result, tell } = mounted({ talk_start: vi.fn(() => reply.promise) });
  let starting: Promise<unknown> = Promise.resolve();
  act(() => {
    starting = result.current.start(null, false);
    void result.current.start(null, false); // pressed twice
  });
  expect(result.current.starting).toBe(true);
  await tell(talkState({ state: "opening", chat_id: "", mic: "" }));
  expect(result.current.state?.state).toBe("opening");
  await tell(talkState());
  await tell(talkState({ state: "thinking" }));
  await act(async () => {
    reply.answer({ ok: true, chat: CHAT });
    expect(await starting).toBeNull();
  });
  expect(result.current.starting).toBe(false);
  expect(result.current.state?.state).toBe("thinking");
  expect(api.talk_start).toHaveBeenCalledTimes(1);
  expect(api.talk_start).toHaveBeenCalledWith(null, false, null);
});

it("asks for the state once a talk has started, in case no event came", async () => {
  const { result, python } = mounted();
  python.state = talkState();
  await act(async () => void (await result.current.start("c1", true)));
  await waitFor(() => expect(result.current.state?.state).toBe("listening"));
});

it("a refused talk leaves its reason, and no line about its end", async () => {
  const refusal: TalkReply = { ok: false, reason: "mic", error: "microphone 'X' not found", hint: "Check it." };
  const { result, tell } = mounted({ talk_start: vi.fn(async () => refusal) });
  let said: unknown;
  await act(async () => {
    const starting = result.current.start("c1", true);
    emit("talk.state", talkState({ state: "opening", mic: "" }));
    said = await starting;
  });
  expect(said).toEqual(refusal);
  await tell(talkState({ state: "ended", ended: "mic", mic: "" }));
  expect(result.current.state).toBeNull();
  expect(result.current.over).toBeNull();
});

it("a talk the owner ended before it opened has no line about its end", async () => {
  const { result } = mounted({ talk_start: vi.fn(async (): Promise<TalkReply> => ({ ok: false, reason: "ended" })) });
  await act(async () => expect(await result.current.start("c1", true)).toEqual({ ok: false, reason: "ended" }));
  expect(result.current.over).toBeNull();
});

it("a talk that can't be asked for says it couldn't start", async () => {
  const { result } = mounted({ talk_start: vi.fn(async () => Promise.reject(new Error("bridge"))) });
  await act(async () => expect(await result.current.start("c1", true)).toEqual({ ok: false }));
  expect(result.current.starting).toBe(false);
});

it("End shows at once, asks once however often it is pressed, and tells how it ended", async () => {
  const { api, result, tell } = mounted();
  await tell(talkState());
  act(() => {
    result.current.end();
    result.current.end();
  });
  expect(result.current.ending).toBe(true);
  expect(result.current.state).not.toBeNull(); // it is still there until Python says so
  await waitFor(() => expect(api.talk_end).toHaveBeenCalledTimes(1));
  await tell(OVER);
  expect(result.current.state).toBeNull();
  expect(result.current.ending).toBe(false);
  expect(result.current.over).toEqual(OVER);
  await tell(OVER); // told twice
  expect(result.current.endings).toBe(1);
  act(() => result.current.end()); // none runs
  expect(api.talk_end).toHaveBeenCalledTimes(1);
});

it("an end that could not be asked for can be pressed again", async () => {
  const talk_end = vi.fn(async () => Promise.reject(new Error("bridge")));
  const { result, tell } = mounted({ talk_end });
  await tell(talkState());
  await act(async () => result.current.end());
  await waitFor(() => expect(result.current.ending).toBe(false));
  expect(result.current.state?.state).toBe("listening");
  await act(async () => result.current.end());
  expect(talk_end).toHaveBeenCalledTimes(2);
});

it("a late end of an earlier talk leaves the newer one alone", async () => {
  const { result, tell, event } = mounted();
  await tell(talkState());
  await event({ ...OVER, chat_id: "c0" }); // another chat's
  await event(OVER); // the same chat's, from the talk before
  expect(result.current.state?.state).toBe("listening");
  expect(result.current.over).toBeNull();
  expect(result.current.endings).toBe(0);
});

it("leaving before the talk has begun ends it as it opens", async () => {
  const reply = held<TalkReply>();
  const talk_end = vi.fn(async () => ({ ok: true }));
  talk_end.mockResolvedValueOnce({ ok: false }); // none runs yet
  const { result, tell } = mounted({ talk_start: vi.fn(() => reply.promise), talk_end });
  act(() => void result.current.start("c1", true));
  await act(async () => result.current.leave());
  expect(talk_end).toHaveBeenCalledTimes(1);
  await tell(talkState({ state: "opening", mic: "" }));
  expect(result.current.state).toBeNull(); // left: the page shows something else
  expect(talk_end).toHaveBeenCalledTimes(2);
  await act(async () => reply.answer({ ok: false, reason: "ended" }));
  expect(talk_end).toHaveBeenCalledTimes(2);
});

it("a talk that started unheard after it was left is ended too", async () => {
  const reply = held<TalkReply>();
  const talk_end = vi.fn(async () => ({ ok: true }));
  talk_end.mockResolvedValueOnce({ ok: false });
  const { result, python } = mounted({ talk_start: vi.fn(() => reply.promise), talk_end });
  act(() => void result.current.start("c1", true));
  await act(async () => result.current.leave());
  python.state = talkState();
  await act(async () => reply.answer({ ok: true, chat: CHAT }));
  await waitFor(() => expect(talk_end).toHaveBeenCalledTimes(2));
});

it("a talk left for a recording is ended by it, and by the window if it is not", async () => {
  const { api, result, tell } = mounted();
  await tell(talkState());
  const recording = held<void>();
  act(() => result.current.leave(recording.promise));
  expect(result.current.state).toBeNull();
  await tell(talkState({ state: "thinking" }));
  expect(api.talk_end).not.toHaveBeenCalled();
  await act(async () => recording.answer());
  await waitFor(() => expect(api.talk_end).toHaveBeenCalledTimes(1));

  await tell({ ...OVER, ended: "recording" });
  await tell(talkState());
  const second = held<void>();
  act(() => result.current.leave(second.promise));
  await tell({ ...OVER, ended: "recording" });
  await act(async () => second.answer());
  expect(api.talk_end).toHaveBeenCalledTimes(1);
  expect(result.current.over?.ended).toBe("recording");
});

it("Skip answers at once, only while there is something to skip", async () => {
  const { api, result, tell } = mounted();
  await tell(talkState());
  await act(async () => result.current.skip());
  expect(api.talk_skip).not.toHaveBeenCalled(); // listening
  await tell(talkState({ state: "speaking" }));
  await act(async () => {
    result.current.skip();
    result.current.skip();
  });
  expect(api.talk_skip).toHaveBeenCalledTimes(1);
  expect(result.current.skipping).toBe(true);
  await tell(talkState());
  expect(result.current.skipping).toBe(false);
});

it("what was typed is taken or not", async () => {
  const talk_say = vi.fn(async () => ({ ok: true }));
  const { result, tell } = mounted({ talk_say });
  await tell(talkState());
  await act(async () => expect(await result.current.say("Hello")).toBe(true));
  talk_say.mockRejectedValueOnce(new Error("bridge"));
  await act(async () => expect(await result.current.say("Hello")).toBe(false));
});

it("asks again as the window comes back", async () => {
  const { result, tell, python } = mounted();
  await tell(talkState());
  python.state = { ...OVER, ended: "silence" }; // told to nobody
  await act(async () => void document.dispatchEvent(new Event("visibilitychange")));
  await waitFor(() => expect(result.current.over?.ended).toBe("silence"));
  expect(result.current.state).toBeNull();
});

// --- The rule: while Python says a talk runs, the page shows it and can end it ---

const OPENING = talkState({ state: "opening", mic: "" });

it.each(["leave", "end"] as const)("a talk that ended before a late ok (%s) leaves nothing on the next one", async (how) => {
  const late = held<TalkReply>();
  const talk_start = vi.fn(async (): Promise<TalkReply> => ({ ok: true, chat: CHAT }));
  talk_start.mockImplementationOnce(() => late.promise);
  const { api, result, tell } = mounted({ talk_start });
  act(() => void result.current.start("c1", true));
  await tell(OPENING);
  await act(async () => result.current[how]());
  await tell(OVER);
  await act(async () => late.answer({ ok: true, chat: CHAT }));
  expect(result.current.state).toBeNull();

  await act(async () => void result.current.start("c1", true));
  await tell(talkState());
  expect(result.current.state?.state).toBe("listening");
  expect(result.current.ending).toBe(false);
  vi.mocked(api.talk_end).mockClear();
  await act(async () => result.current.end());
  expect(api.talk_end).toHaveBeenCalledTimes(1);
});

/** A talk left, and still closing. */
async function closing(overrides: Partial<EvraApi> = {}) {
  const page = mounted(overrides);
  await page.tell(talkState());
  await act(async () => page.result.current.leave());
  return page;
}

it("Talk pressed while the last talk closes is held, and starts once that is over", async () => {
  const { api, result, tell } = await closing();
  act(() => void result.current.start("c2", false));
  expect(result.current.starting).toBe(true);
  expect(api.talk_start).not.toHaveBeenCalled();
  await tell(OVER);
  await waitFor(() => expect(api.talk_start).toHaveBeenCalledWith("c2", false, null));
});

it.each(["start", "leave", "end"] as const)("a held press is given up by %s", async (how) => {
  const { api, result, tell } = await closing();
  act(() => void result.current.start("c2", false));
  await act(async () => void result.current[how]("c2" as never, false as never));
  expect(result.current.starting).toBe(false);
  await tell(OVER);
  expect(api.talk_start).not.toHaveBeenCalled();
});

it("a talk asked for as the last one lets go of its place is asked for again", async () => {
  const talk_start = vi.fn(async (): Promise<TalkReply> => ({ ok: true, chat: CHAT }));
  talk_start.mockResolvedValueOnce({ ok: false, reason: "busy" });
  const { result, tell } = await closing({ talk_start });
  let said: unknown = "nothing yet";
  act(() => void result.current.start("c1", true).then((reply) => (said = reply)));
  await tell(OVER);
  await waitFor(() => expect(said).toBeNull());
  expect(talk_start).toHaveBeenCalledTimes(2);
});

it("a lost end is found by asking, and then nothing more is asked", async () => {
  vi.useFakeTimers();
  const { api, result, python, tell } = mounted();
  await tell(talkState());
  await act(async () => result.current.end());
  python.state = OVER; // told to nobody
  await act(() => vi.advanceTimersByTimeAsync(3_000));
  expect(result.current.state).toBeNull();
  expect(result.current.over).toEqual(OVER);
  const asked = vi.mocked(api.talk_state).mock.calls.length;
  await act(() => vi.advanceTimersByTimeAsync(60_000));
  expect(api.talk_state).toHaveBeenCalledTimes(asked);
});

it("an end that was taken and never came can be pressed again", async () => {
  vi.useFakeTimers();
  const { api, result, tell } = mounted();
  await tell(talkState());
  await act(async () => result.current.end());
  await act(() => vi.advanceTimersByTimeAsync(8_000));
  expect(result.current.state?.state).toBe("listening");
  expect(result.current.ending).toBe(false);
  await act(async () => result.current.end());
  expect(api.talk_end).toHaveBeenCalledTimes(2);
});

it("a talk that was left is told of until its microphone is off", async () => {
  const { result, tell } = await closing();
  expect(result.current.state).toBeNull();
  expect(result.current.closing).toBe(true);
  await tell(OVER);
  expect(result.current.closing).toBe(false);
});

it("a started talk whose state can't be read shows by its answer", async () => {
  const { result } = mounted({ talk_state: vi.fn(async () => Promise.reject(new Error("bridge"))) });
  await act(async () => void (await result.current.start("c1", true)));
  expect(result.current.state).toMatchObject({ state: "listening", chat_id: "c1" });
});

it("a state that was lost on the way is found while the talk runs", async () => {
  vi.useFakeTimers();
  const { result, python, tell } = mounted();
  await tell(talkState({ state: "speaking" }));
  python.state = talkState();
  await act(() => vi.advanceTimersByTimeAsync(3_000));
  expect(result.current.state?.state).toBe("listening");
});

// --- Calls that never answer ---

const never = <T,>() => new Promise<T>(() => {});

it("an end that Python never answers can be pressed again", async () => {
  vi.useFakeTimers();
  const first = held<{ ok: boolean }>();
  const talk_end = vi.fn(() => never<{ ok: boolean }>()).mockImplementationOnce(() => first.promise);
  const { result, tell } = mounted({ talk_end });
  await tell(talkState());
  await act(async () => result.current.end());
  await act(() => vi.advanceTimersByTimeAsync(8_000));
  expect(result.current.ending).toBe(false);
  expect(result.current.state?.state).toBe("listening");
  await act(async () => first.answer({ ok: true })); // of an end given up
  await act(async () => result.current.end());
  expect(talk_end).toHaveBeenCalledTimes(2);
  expect(result.current.ending).toBe(true);
});

it("a talk that came and went is over, though talk_start never answers", async () => {
  const talk_start = vi.fn(() => never<TalkReply>());
  const { result, tell } = mounted({ talk_start });
  let said: unknown = "nothing yet";
  act(() => void result.current.start("c1", true).then((reply) => (said = reply)));
  await tell(OPENING);
  await tell(talkState());
  await tell(OVER);
  expect(result.current.starting).toBe(false);
  expect(result.current.over).toEqual(OVER);
  await waitFor(() => expect(said).toBeNull()); // it did start
  await act(async () => void result.current.start("c1", true));
  expect(talk_start).toHaveBeenCalledTimes(2);
});

it.each([
  ["ended as it opened", 6_000, true],
  ["was never told of", 20_000, false],
])("a start that never answers, of a talk that %s, is given up", async (_what, ms, opens) => {
  vi.useFakeTimers();
  const { result, python, tell } = mounted({ talk_start: vi.fn(() => never<TalkReply>()) });
  python.state = OVER;
  let said: unknown = "nothing yet";
  act(() => void result.current.start("c1", true).then((reply) => (said = reply)));
  if (opens) {
    await tell(OPENING);
    await tell(OVER);
  }
  await act(() => vi.advanceTimersByTimeAsync(ms));
  expect(result.current.starting).toBe(false);
  expect(said).toEqual({ ok: false });
});

it("a talk that opens after its start was given up keeps what was asked of it", async () => {
  vi.useFakeTimers();
  const { api, result, python, tell } = mounted({ talk_start: vi.fn(() => never<TalkReply>()) });
  python.state = OVER;
  act(() => void result.current.start("c1", true));
  await act(async () => result.current.leave());
  await act(() => vi.advanceTimersByTimeAsync(20_000));
  vi.mocked(api.talk_end).mockClear();
  await tell(OPENING);
  expect(api.talk_end).toHaveBeenCalledTimes(1);
  expect(result.current.closing).toBe(true);
});

it("a talk that ran is not said to have failed to start", async () => {
  const reply = held<TalkReply>();
  const { result, tell } = mounted({ talk_start: vi.fn(() => reply.promise.then(() => Promise.reject(new Error("bridge")))) });
  let said: unknown = "nothing yet";
  act(() => void result.current.start("c1", true).then((r) => (said = r)));
  await tell(talkState());
  await act(async () => reply.answer({ ok: true }));
  await tell(OVER);
  expect(said).toBeNull();
});

it("a first look that fails is tried again until it answers", async () => {
  vi.useFakeTimers();
  const talk_state = vi.fn(async (): Promise<TalkState | null> => talkState({ state: "speaking" }));
  talk_state.mockRejectedValueOnce(new Error("bridge")).mockRejectedValueOnce(new Error("bridge"));
  const { result } = mounted({ talk_state });
  await act(() => vi.advanceTimersByTimeAsync(1_000));
  expect(result.current.state).toBeNull();
  await act(() => vi.advanceTimersByTimeAsync(5_000));
  expect(result.current.state?.state).toBe("speaking");
});

it("looks go one at a time, and one that never answers is given up", async () => {
  vi.useFakeTimers();
  const { result, api, tell } = mounted();
  await tell(talkState());
  await act(() => vi.advanceTimersByTimeAsync(10));
  const looks = vi.mocked(api.talk_state).mockClear();
  looks.mockImplementationOnce(() => never());
  await act(() => vi.advanceTimersByTimeAsync(5_000));
  expect(looks).toHaveBeenCalledTimes(1);
  looks.mockImplementation(async () => talkState({ state: "thinking" }));
  await act(() => vi.advanceTimersByTimeAsync(8_000));
  expect(result.current.state?.state).toBe("thinking");
});

it("a look that finds nothing new draws nothing", async () => {
  vi.useFakeTimers();
  let seconds = 1;
  setApiForTests(makeFakeApi({ talk_state: vi.fn(async () => talkState({ seconds: seconds++ })) }));
  let draws = 0;
  renderHook(() => {
    draws++;
    return useTalk();
  });
  await act(() => vi.advanceTimersByTimeAsync(3_000));
  const before = draws;
  await act(() => vi.advanceTimersByTimeAsync(20_000));
  expect(draws).toBe(before);
});

it("why a talk didn't open is still said when its end is told first", async () => {
  vi.useFakeTimers();
  const reply = held<TalkReply>();
  const { result, tell } = mounted({ talk_start: vi.fn(() => reply.promise) });
  let said: unknown = "nothing yet";
  act(() => void result.current.start("c1", true).then((r) => (said = r)));
  await tell(OPENING);
  await act(() => vi.advanceTimersByTimeAsync(1_900));
  await tell({ ...OVER, ended: "mic" });
  await act(() => vi.advanceTimersByTimeAsync(1_500)); // as long as Python may take
  const refusal: TalkReply = { ok: false, reason: "mic", error: "not found", hint: "" };
  await act(async () => reply.answer(refusal));
  expect(said).toEqual(refusal);
});

// --- A talk that opens after all, once the owner was told it couldn't start ---

/** Talk pressed in `chatId`, and given up: its `talk_start` never answered, or failed. */
async function gaveUp(how: "unanswered" | "failed", chatId: string | null = "c1") {
  vi.useFakeTimers();
  const talk_start = vi.fn(() => never<TalkReply>());
  if (how === "failed") talk_start.mockImplementationOnce(() => Promise.reject(new Error("bridge")));
  const page = mounted({ talk_start }, OVER);
  let said: unknown = "nothing yet";
  act(() => void page.result.current.start(chatId, true).then((reply) => (said = reply)));
  await act(() => vi.advanceTimersByTimeAsync(20_000));
  expect(said).toEqual({ ok: false });
  return { ...page, talk_start };
}

it.each(["unanswered", "failed"] as const)("a talk that couldn't start (%s) and opens later is ended at once", async (how) => {
  const { api, result, tell } = await gaveUp(how);
  await tell(OPENING);
  expect(api.talk_end).toHaveBeenCalledTimes(1);
  expect(result.current.state).toBeNull();
  expect(result.current.closing).toBe(true);
  expect(result.current.follow).toBe(false);
  await tell(talkState());
  await act(() => vi.advanceTimersByTimeAsync(10_000)); // it won't end
  expect(result.current.state?.state).toBe("listening");
  expect(result.current.follow).toBe(false);
});

it("it is found and ended though nothing tells of it", async () => {
  const { api, python } = await gaveUp("unanswered");
  python.state = talkState();
  await act(() => vi.advanceTimersByTimeAsync(3_000));
  expect(api.talk_end).toHaveBeenCalledTimes(1);
});

it.each(["leave", "end"] as const)("a talk that came and went, unanswered, and comes back after %s is ended", async (how) => {
  const { api, result, tell } = mounted({ talk_start: vi.fn(() => never<TalkReply>()) });
  act(() => void result.current.start("c1", true));
  await tell(talkState());
  await tell(OVER);
  await act(async () => result.current[how]());
  expect(api.talk_end).not.toHaveBeenCalled();
  await tell(talkState());
  expect(api.talk_end).toHaveBeenCalledTimes(1);
  expect(result.current.closing).toBe(true);
  expect(result.current.follow).toBe(false);
});

const BUSY: TalkReply = { ok: false, reason: "busy" };

it.each([
  ["another chat", "c2", "told first"],
  ["another chat", "c2", "answered first"],
  ["the same chat", "c1", "told first"],
  ["the same chat", "c1", "answered first"],
] as const)("Talk pressed again in %s (%s, %s): the late talk is ended, and then this one starts", async (_what, chatId, order) => {
  const { api, result, python, tell, talk_start } = await gaveUp("unanswered");
  const second = held<TalkReply>();
  talk_start.mockImplementationOnce(() => second.promise).mockImplementationOnce(async () => {
    python.state = talkState({ state: "opening", chat_id: chatId, mic: "" });
    return { ok: true, chat: CHAT };
  });
  let said: unknown = "nothing yet";
  act(() => void result.current.start(chatId, true).then((reply) => (said = reply)));
  if (order === "told first") {
    await tell(OPENING);
    expect(result.current.follow && result.current.state?.chat_id !== chatId).toBe(false);
  } else python.state = OPENING;
  await act(async () => second.answer(BUSY));
  expect(api.talk_end).toHaveBeenCalledTimes(1);
  expect(result.current.closing).toBe(true);
  expect(result.current.waiting).toBe(true);
  expect(said).toBe("nothing yet");
  await tell(OVER);
  expect(talk_start).toHaveBeenCalledTimes(3);
  expect(talk_start).toHaveBeenLastCalledWith(chatId, true, null);
  await tell(talkState({ chat_id: chatId }));
  expect(said).toBeNull();
  expect(result.current.state?.chat_id).toBe(chatId);
  expect(result.current.follow).toBe(true);
  expect(api.talk_end).toHaveBeenCalledTimes(1);
});

it("a late talk that opens after the next press was refused is ended too", async () => {
  const { api, result, tell, talk_start } = await gaveUp("unanswered");
  talk_start.mockImplementationOnce(async () => BUSY);
  await act(async () => expect(await result.current.start("c2", true)).toEqual(BUSY));
  await tell(OPENING);
  expect(api.talk_end).toHaveBeenCalledTimes(1);
  expect(result.current.closing).toBe(true);
});

it("the page follows no new chat until it is known whose talk it is", async () => {
  const { api, result, tell, talk_start } = await gaveUp("unanswered", null);
  const second = held<TalkReply>();
  talk_start.mockImplementationOnce(() => second.promise);
  act(() => void result.current.start(null, true));
  await tell(talkState({ chat_id: "c9" }));
  expect(result.current.goes).toBe(false);
  await act(async () => second.answer({ ok: true, chat: { ...CHAT, id: "c9" } })); // its own
  expect(result.current.goes).toBe(true);
  expect(api.talk_end).not.toHaveBeenCalled();
});

it("a talk that is told of isn't starting, though talk_start hasn't answered", async () => {
  const { result, tell } = mounted({ talk_start: vi.fn(() => never<TalkReply>()) });
  act(() => void result.current.start("c1", true));
  expect(result.current.starting).toBe(true);
  await tell(talkState());
  expect(result.current.starting).toBe(false);
});

it("a talk that ignored one end stays shown when it is left again", async () => {
  const talk_end = vi.fn(async () => ({ ok: false }));
  const { result, tell } = mounted({ talk_end });
  await tell(talkState());
  await act(async () => result.current.leave());
  expect(result.current.state?.state).toBe("listening");
  talk_end.mockResolvedValue({ ok: true });
  await act(async () => result.current.leave());
  expect(talk_end).toHaveBeenCalledTimes(2);
  expect(result.current.state?.state).toBe("listening");
  expect(result.current.closing).toBe(false);
  await act(async () => result.current.end());
  expect(result.current.ending).toBe(true);
});

it.each([true, false])("a press whose talk starts after all, the late one being over in time, is kept (told first: %s)", async (toldFirst) => {
  const { api, result, python, tell, talk_start } = await gaveUp("unanswered");
  const second = held<TalkReply>();
  talk_start.mockImplementationOnce(() => second.promise);
  act(() => void result.current.start("c2", true));
  await tell(OPENING); // the late one, in c1
  expect(result.current.waiting).toBe(true);
  await tell(OVER);
  python.state = talkState({ chat_id: "c2" });
  if (toldFirst) await tell(python.state);
  await act(async () => second.answer({ ok: true, chat: { ...CHAT, id: "c2" } }));
  expect(result.current.state?.chat_id).toBe("c2");
  expect(result.current.follow).toBe(true);
  expect(result.current.waiting).toBe(false);
  expect(api.talk_end).toHaveBeenCalledTimes(1);
  expect(talk_start).toHaveBeenCalledTimes(2);
});

it("an end taken before the talk was told of is asked again as it opens", async () => {
  const { api, result, tell } = mounted({ talk_start: vi.fn(() => never<TalkReply>()) });
  act(() => void result.current.start("c1", true));
  await act(async () => result.current.leave());
  expect(api.talk_end).toHaveBeenCalledTimes(1);
  await tell(OPENING);
  expect(api.talk_end).toHaveBeenCalledTimes(2);
});
