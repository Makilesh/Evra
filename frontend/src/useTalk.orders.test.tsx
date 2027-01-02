// A few hundred random orders of what the owner does and what reaches the page, against a small
// model of Python's talk. Calls are answered whenever or never, events come late, twice or not at all.
import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { emit, setApiForTests, type TalkReply, type TalkState } from "@/bridge";
import { CHAT, makeFakeApi, talkState } from "@/test/fakeApi";
import { useTalk } from "@/useTalk";

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  vi.useRealTimers();
  setApiForTests(null);
});

/** Numbers from 0 to 1, the same for the same seed (mulberry32). */
function random(seed: number) {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const ENDED = talkState({ state: "ended", ended: "owner" });

async function play(seed: number, steps: number) {
  const next = random(seed);
  const pick = <T,>(of: T[]): T => of[Math.floor(next() * of.length)];
  const log: string[] = [];

  // Python: what it is, what it has told, and the calls it has not answered
  let truth: TalkState = { ...ENDED, ended: "" };
  let closing = false; // told to end, and not over yet
  let start: ((reply: TalkReply) => void) | null = null;
  let events: TalkState[] = [];
  let told: TalkState[] = []; // events that came: one may come again
  let answers: (() => void)[] = [];
  let wanted = false; // the owner's last word on talking
  let given = false; // since the last press, the owner left or ended it, or was told it couldn't start
  let presses = 0;
  let opensLate: (() => void) | null = null; // Python was asked, has its place, and tells nothing yet
  let prompt = false; // calls are answered at once
  const python = (state: TalkState) => {
    truth = state;
    events.push(state);
  };
  const answered = <T,>(value: T): Promise<T> =>
    new Promise((resolve, reject) => {
      if (!prompt && next() < 0.05) return; // never
      const fails = !prompt && next() < 0.05;
      const answer = () => (fails ? reject(new Error("bridge")) : resolve(value));
      if (prompt) answer();
      else answers.push(answer);
    });
  const over = () => {
    closing = false;
    python({ ...truth, state: "ended", ended: "owner" });
    start?.(pick<TalkReply>([{ ok: false, reason: "ended" }, { ok: true, chat: CHAT }]));
    start = null;
  };
  const api = makeFakeApi({
    talk_state: vi.fn(() => answered(truth)),
    talk_end: vi.fn(() => {
      const ok = truth.state !== "ended";
      if (ok) closing = true;
      return answered({ ok });
    }),
    talk_start: vi.fn((chatId: string | null) => {
      expect(wanted, "a microphone nobody asked for").toBe(true);
      if (truth.state !== "ended" || opensLate) return answered<TalkReply>({ ok: false, reason: "busy" });
      const opens = () => python(talkState({ state: "opening", chat_id: chatId ?? "", mic: "" }));
      if (next() < 0.8) opens();
      else opensLate = opens;
      return new Promise<TalkReply>((resolve) => {
        start = (reply) => void answered(reply).then(resolve, () => resolve(reply));
      });
    }),
  });
  setApiForTests(api);
  const { result, unmount } = renderHook(() => useTalk());
  const page = () => result.current;
  const shown = () => page().state !== null || page().closing;

  const hear = (state: TalkState) => {
    emit("talk.state", state);
    told.push(state);
  };
  const doings: Record<string, () => void> = {
    start: () => {
      const gives = page().starting;
      if (!page().state) wanted = !gives;
      if (wanted) given = false;
      const press = ++presses;
      void page()
        .start(pick(["c1", "c2", null]), true)
        .then((reply) => {
          if (reply && !reply.reason && press === presses) [wanted, given] = [false, true];
        });
    },
    end: () => {
      if (page().state || page().starting) wanted = false;
      given = true;
      page().end();
    },
    leave: () => {
      wanted = false;
      given = true;
      page().leave();
    },
    opens: () => {
      opensLate?.();
      opensLate = null;
    },
    goesOn: () => {
      if (truth.state === "ended") return;
      if (closing) return over();
      const state = truth.state === "opening" ? "listening" : pick(["listening", "thinking", "speaking"] as const);
      python({ ...truth, state, chat_id: truth.chat_id || "c9", mic: "Headset" });
      start?.({ ok: true, chat: { ...CHAT, id: truth.chat_id } });
      start = null;
    },
    endsItself: () => {
      if (truth.state !== "ended") over();
    },
    event: () => {
      const state = events.shift();
      if (state) hear(state);
    },
    lost: () => void events.shift(),
    again: () => {
      if (told.length) emit("talk.state", pick(told));
    },
    other: () => emit("talk.state", { ...pick([ENDED, talkState()]), chat_id: "c0" }),
    answer: () => {
      const answer = answers.splice(Math.floor(next() * answers.length), 1)[0];
      answer?.();
    },
    wait: () => void vi.advanceTimersByTime(pick([50, 400, 2_000])),
  };
  const often = ["event", "event", "event", "answer", "answer", "answer", "answer", "goesOn", "goesOn", ...Object.keys(doings)];

  /** Python answers, and the clock runs: what the page shows is what is. */
  const settle = async () => {
    log.push("settle");
    prompt = true;
    await act(async () => {
      answers.splice(0).forEach((answer) => answer());
      await vi.advanceTimersByTimeAsync(20_000); // longer than it waits for any answer
    });
    // the slowest opens too, after all that was given up
    await act(async () => doings.opens());
    if (next() < 0.5) events = []; // and nothing tells of it
    await act(() => vi.advanceTimersByTimeAsync(3_000));
    if (given && truth.state !== "ended") {
      // or its strip is there again, when the end got lost: the talk "won't end"
      expect(closing || page().state !== null, "one given up is told to end").toBe(true);
      expect(page().goes, "and the page stays").toBe(false);
    }
    // a talk asked for and still opening opens; one told to end does
    if (truth.state === "opening" || closing) await act(async () => doings.goesOn());
    events = []; // lost, all of them
    await act(() => vi.advanceTimersByTimeAsync(9_000));
    expect(shown(), `shown, with Python ${truth.state}`).toBe(truth.state !== "ended");
    if (truth.state !== "ended" && !closing) expect(page().state?.state).toBe(truth.state);
    if (truth.state !== "ended") {
      // and it can be ended
      wanted = false;
      await act(async () => page().end());
      expect(closing, "End is taken").toBe(true);
      await act(async () => over());
      events = [];
      await act(() => vi.advanceTimersByTimeAsync(9_000));
      expect(shown()).toBe(false);
    }
    if (!start) expect(page().starting).toBe(false); // else a held press has just begun
    prompt = false;
    told = [];
  };

  try {
    for (let n = 0; n < steps; n++) {
      const what = pick(often);
      const event = what === "event" ? events[0] : undefined;
      log.push(event ? `event ${event.state} ${event.chat_id}` : what);
      const before = page().state?.chat_id;
      await act(async () => doings[what]());
      // told that this talk runs, the page shows it at once, by the word it was told
      if (event && event.state !== "ended" && (!before || !event.chat_id || before === event.chat_id)) {
        expect(shown(), `shown after ${event.state}`).toBe(true);
        if (page().state) expect(page().state?.state).toBe(event.state);
      }
      // nothing of an earlier talk on this one: it is only ending if Python was told so
      if (truth.state !== "ended" && !closing && wanted && !page().waiting) expect(page().closing || page().ending, "ending").toBe(false);
      if (n % 25 === 24) await settle();
    }
  } catch (error) {
    throw new Error(`seed ${seed}: ${log.join(", ")}\n${String(error)}`);
  } finally {
    unmount();
  }
}

it("whatever the order, the page shows the talk that runs, and can end it", async () => {
  for (let seed = 1; seed <= 300; seed++) await play(seed, 50);
}, 60_000);
