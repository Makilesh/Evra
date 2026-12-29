// A talk, for the window (evra.services.talk): how it goes is what Python says, by `talk.state` or
// `talk_state`, and never guessed. The hook lives as long as the window, so a talk goes on being
// followed whatever page shows, and only `start` ever turns the microphone on. Events may come
// before the answer to `talk_start`, twice, or late: an end is looked up before it is believed,
// since it may be an earlier talk's.
import { useCallback, useEffect, useRef, useState } from "react";
import { getApi, onEvent, type TalkReply, type TalkState } from "@/bridge";

const runs = (talk: TalkState | null) => talk !== null && talk.state !== "ended";

export function useTalk() {
  /** The newest state heard of. */
  const [latest, setLatest] = useState<TalkState | null>(null);
  const [starting, setStarting] = useState(false);
  const [ending, setEnding] = useState(false);
  const [left, setLeft] = useState(false);
  const [skipping, setSkipping] = useState(false);
  const [over, setOver] = useState<TalkState | null>(null);
  const [endings, setEndings] = useState(0);

  // The same, for what happens between two renders.
  const now = useRef<TalkState | null>(null);
  const pressed = useRef(false); // Talk was, and Python has not answered
  const opened = useRef(false); // it has listened: how it ends is worth a line
  const unwanted = useRef(false); // ended or left here: it goes as soon as Python takes the end
  const asked = useRef(false); // Python was asked to end it
  const skipped = useRef(false);
  /** States told so far: an answer to `talk_state` that comes after a newer one is dropped. */
  const told = useRef(0);

  const wanted = useCallback(() => {
    unwanted.current = asked.current = false;
    setEnding(false);
    setLeft(false);
  }, []);

  /** Ask Python to end the talk, once: again only when none ran yet, or it could not be asked.
   *  `after`: something that ends it by itself, waited for first. */
  const askEnd = useCallback(
    async (after?: Promise<unknown>) => {
      if (asked.current) return;
      asked.current = true;
      if (after) {
        await after.catch(() => {});
        if (!pressed.current && !runs(now.current)) return;
      }
      let ok = false;
      try {
        ok = (await (await getApi()).talk_end()).ok;
      } catch {
        // not asked
      }
      if (ok) return; // the end is told as a state
      asked.current = false;
      if (!pressed.current) wanted(); // else it is asked again as the talk opens
    },
    [wanted],
  );

  const settle = useCallback(
    (next: TalkState) => {
      const ran = runs(now.current);
      if (!runs(next) && !ran) return; // an end known already, or from before the window opened
      now.current = next;
      setLatest(next);
      skipped.current = false;
      setSkipping(false);
      if (runs(next)) {
        if (next.state !== "opening") opened.current = true;
        if (unwanted.current) void askEnd();
        return;
      }
      if (opened.current) setOver(next);
      opened.current = false;
      setEndings((n) => n + 1);
      if (!pressed.current) wanted();
    },
    [askEnd, wanted],
  );

  const read = useCallback(
    async (otherwise: TalkState | null = null) => {
      const before = told.current;
      let state: TalkState | null = null;
      try {
        state = await (await getApi()).talk_state();
      } catch {
        // the next event tells
      }
      const known = state ?? otherwise;
      if (known && told.current === before) settle(known);
    },
    [settle],
  );

  const hear = useCallback(
    (next: TalkState) => {
      told.current++;
      if (runs(next)) return settle(next);
      if (!runs(now.current)) return;
      const chatId = now.current?.chat_id;
      if (next.chat_id && chatId && next.chat_id !== chatId) return;
      void read(next); // an earlier talk's end may come late
    },
    [settle, read],
  );

  useEffect(() => {
    const comesBack = () => {
      if (document.visibilityState === "visible") void read();
    };
    document.addEventListener("visibilitychange", comesBack);
    const off = onEvent("talk.state", (payload) => hear(payload as TalkState));
    void read();
    return () => {
      document.removeEventListener("visibilitychange", comesBack);
      off();
    };
  }, [hear, read]);

  /** The owner pressed Talk. Null once it runs (or did already); else Python's refusal. */
  const start = useCallback(
    async (chatId: string | null, save: boolean): Promise<TalkReply | null> => {
      if (pressed.current || runs(now.current)) return null;
      pressed.current = true;
      setStarting(true);
      setOver(null);
      opened.current = false;
      let reply: TalkReply = { ok: false };
      try {
        reply = await (await getApi()).talk_start(chatId, save);
      } catch {
        // refused, for no reason known
      }
      pressed.current = false;
      setStarting(false);
      if (!reply.ok && !runs(now.current)) wanted();
      await read();
      return reply.ok ? null : reply;
    },
    [read, wanted],
  );

  const end = useCallback(() => {
    if (!runs(now.current)) return;
    unwanted.current = true;
    setEnding(true);
    void askEnd();
  }, [askEnd]);

  /** The page shows something else now, so the talk ends, and is not shown while it does. */
  const leave = useCallback(
    (after?: Promise<unknown>) => {
      if (!pressed.current && !runs(now.current)) return;
      unwanted.current = true;
      setLeft(true);
      void askEnd(after);
    },
    [askEnd],
  );

  /** Cut the answer off. The state that follows says it is done. */
  const skip = useCallback(() => {
    const state = now.current?.state;
    if ((state !== "thinking" && state !== "speaking") || skipped.current || unwanted.current) return;
    skipped.current = true;
    setSkipping(true);
    getApi()
      .then((api) => api.talk_skip())
      .catch(() => ({ ok: false }))
      .then(({ ok }) => {
        if (ok) return;
        skipped.current = false;
        setSkipping(false);
      });
  }, []);

  /** A typed turn; false when it was not taken. */
  const say = useCallback(async (text: string) => {
    try {
      return (await (await getApi()).talk_say(text)).ok;
    } catch {
      return false;
    }
  }, []);

  /** The line about the last talk's end has had its time. */
  const forget = useCallback(() => setOver(null), []);

  return {
    /** The talk the page shows; null for none, and for one that was left and is ending. */
    state: runs(latest) && !left ? latest : null,
    /** Talk was pressed, and it is not known yet whether it starts. */
    starting,
    /** End talk was pressed, and it has not ended yet. */
    ending,
    skipping,
    /** How the last talk ended, once it had listened; until the next one, or `forget`. */
    over,
    /** How many have ended here: each may have left more in its chat than was told. */
    endings,
    start,
    end,
    leave,
    skip,
    say,
    forget,
  };
}

export type Talk = ReturnType<typeof useTalk>;
