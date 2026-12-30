// A talk, for the window (evra.services.talk). What Python last said of it, by `talk.state`,
// `talk_state` or the answer to `talk_start`, is what shows. What the owner asked of it (its wish)
// is kept on the talk itself and goes with it, so nothing of one talk can hide or hold back the
// next; and a wish that Python doesn't carry out is dropped, which brings the strip back. Events
// may come late, twice or never, and a call may never be answered, so Python is asked again for as
// long as a talk is about, and nothing waits for an answer without end.
// It lives as long as the window, and only `start` ever turns the microphone on.
import { useEffect, useState } from "react";
import { getApi, onEvent, type TalkReply, type TalkState } from "@/bridge";

/** Between two looks at a talk that goes on by itself. */
const LOOK_MS = 2_000;
/** And, sooner at first, at one that Python was told to end; after the last of these, LOOK_MS. */
const ENDING_LOOKS_MS = [300, 600, 1_200];
/** Looks that found it running all the same: then the end is given up, and can be pressed again. */
const ENDING_LOOKS = 4;
/** A look not answered by now is given up, and another one taken. */
const LOOK_LIMIT_MS = 5_000;
/** Looks that find no talk while `talk_start` has not answered, and it is given up: soon for one
 *  that opened and went, whose refusal may be on its way; later for one never told of. */
const GONE_LOOKS = 2;
const NEVER_LOOKS = 8;
/** For this long after a talk ends, its place may still be taken: Python says "busy", and is asked
 *  again. */
const LETS_GO_MS = 2_000;
const AGAIN_MS = 250;

/** One talk, from the press on Talk, or from the first word of one that runs, until it is over. */
interface Run {
  /** Python's last word on it while it runs; null before it opens. */
  talk: TalkState | null;
  /** `talk_start` has not answered. Until it does, or the talk has been and gone, an end may be the
   *  talk's before. */
  pending: boolean;
  /** Ends the wait for that answer. */
  giveUp: () => void;
  /** The page goes where it is: Talk was pressed here, or it ran as the window opened. Never again
   *  once it was left. */
  follow: boolean;
  /** Talk was pressed once more meanwhile: it is not asked for again. */
  once: boolean;
  wish: "" | "end" | "leave";
  /** Python and the end: not asked; about to be, by something else first; asked; taken. */
  asked: "" | "waiting" | "asking" | "taken";
  /** Which time of asking this is: the answer to one given up says nothing. */
  asking: number;
  /** Looks since that found it still running. */
  looks: number;
  /** Looks that found none, while `talk_start` has not answered. */
  blanks: number;
  /** It has been told of. */
  opened: boolean;
  /** It has listened: how it ends is worth a line. */
  listened: boolean;
  skipping: boolean;
}

/** Talk, pressed while the talk before was closing. */
interface Press {
  chatId: string | null;
  save: boolean;
  answer: (reply: Promise<TalkReply | null> | null) => void;
}

interface View {
  run: Pick<Run, "talk" | "pending" | "wish" | "skipping" | "follow"> | null;
  waiting: boolean;
  over: TalkState | null;
  endings: number;
}

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
/** The seconds count up by themselves, and nothing shows them. */
const same = (a: unknown, b: unknown) => {
  const plain = (value: unknown) => JSON.stringify(value, (key, field: unknown) => (key === "seconds" ? undefined : field));
  return plain(a) === plain(b);
};

/** Follows the talks, one after another, and draws each change. */
function following(draw: (view: View) => void) {
  let run: Run | null = null;
  /** The last one, when its `talk_start` was given up: a talk found next is that one, late. */
  let late: Run | null = null;
  let press: Press | null = null;
  let over: TalkState | null = null;
  let endings = 0;
  let endedAt = -Infinity;
  /** Counts events and questions: an answer to `talk_state` older than what is known is dropped. */
  let count = 0;
  let known = 0;
  let timer: number | undefined;
  let watching = false;
  /** Python has said once how it goes; and whether the first look, as the window opened, is over. */
  let answered = false;
  let looked = false;
  let drawn: View | null = null;

  function changed() {
    const { talk = null, pending = false, wish = "", skipping = false, follow = false } = run ?? {};
    const view: View = { run: run && { talk, pending, wish, skipping, follow }, waiting: press !== null, over, endings };
    if (same(view, drawn)) return;
    drawn = view;
    draw(view);
  }

  function begun(pending: boolean): Run {
    late = null;
    run = {
      talk: null, pending, giveUp: () => {}, follow: pending || !looked, once: false, wish: "", asked: "",
      asking: 0, looks: 0, blanks: 0, opened: false, listened: false, skipping: false,
    };
    lookLater();
    return run;
  }

  /** The talk whose start was given up opens after all, with what was asked of it since. */
  function revived(): Run | null {
    if (!late) return null;
    run = late;
    late = null;
    run.pending = false;
    run.asked = "";
    run.looks = 0;
    lookLater();
    return run;
  }

  function giveUpPress() {
    press?.answer(null);
    press = null;
  }

  /** The run is over once Python has answered the press, and says that no talk runs. */
  function closeIfOver() {
    if (!run || run.pending || run.talk) return;
    run = null;
    lookLater();
    const next = press;
    press = null;
    next?.answer(begin(next.chatId, next.save));
  }

  /** Wait no longer for `talk_start`. */
  function giveUpStart(of: Run) {
    of.pending = false;
    of.giveUp();
    closeIfOver();
    if (run === null) late = of; // no press was waiting
  }

  function settle(next: TalkState | null) {
    if (next && next.state !== "ended") {
      const now = run ?? revived() ?? begun(false);
      if (!same(now.talk, next)) {
        now.talk = next;
        now.skipping = false;
      }
      now.opened = true;
      now.blanks = 0;
      if (next.state !== "opening") now.listened = true;
      if (now.wish) void askEnd(now);
    } else if (run) {
      const now = run;
      if (now.talk) {
        endings++;
        endedAt = Date.now();
        if (now.listened && next) over = next;
      }
      now.talk = null;
      now.skipping = false;
      if (now.pending && now.listened) giveUpStart(now);
      else closeIfOver();
    }
    changed();
  }

  async function ask(): Promise<boolean> {
    const asked = ++count;
    let state: TalkState | null | undefined;
    try {
      state = await Promise.race([getApi().then((api) => api.talk_state()), wait(LOOK_LIMIT_MS).then(() => undefined)]);
    } catch {
      // not known
    }
    const news = state !== undefined && asked > known;
    if (state !== undefined) answered = true;
    if (state !== undefined && news) {
      known = asked;
      settle(state);
    }
    looked = true;
    return news;
  }

  let looking: Promise<boolean> | null = null;
  let next: Promise<boolean> | null = null;
  /** Ask Python how it goes, once it has answered the look before. False when that is not known, or
   *  something newer is. */
  function look(): Promise<boolean> {
    if (looking) {
      next ??= looking.then(() => {
        next = null;
        return look();
      });
      return next;
    }
    looking = ask().finally(() => {
      looking = null;
    });
    return looking;
  }

  function lookLater() {
    clearTimeout(timer);
    if (!watching || (!run && answered)) return;
    const asked = run?.asked === "asking" || run?.asked === "taken";
    timer = window.setTimeout(() => {
      if (run) counted(run);
      if (!looking) void look();
      lookLater();
    }, (asked && ENDING_LOOKS_MS[run?.looks ?? 0]) || LOOK_MS);
  }

  /** One more look, and what has not come by now is given up. */
  function counted(now: Run) {
    if (!now.talk) {
      if (now.pending && ++now.blanks > (now.opened ? GONE_LOOKS : NEVER_LOOKS)) {
        giveUpStart(now);
        changed();
      }
      return;
    }
    // one still opening ends as soon as it can, however long that takes, once Python took the end
    const due = now.asked === "asking" || (now.asked === "taken" && now.talk.state !== "opening");
    if (due && ++now.looks > ENDING_LOOKS) dropWish(now);
  }

  function dropWish(of: Run) {
    of.wish = of.asked = "";
    of.looks = 0;
    giveUpPress(); // the talk is there again, in the box's place
    changed();
  }

  /** Have Python end it. One that has not opened can't be told yet: it is asked again as it does. */
  async function askEnd(of: Run): Promise<void> {
    if (of !== run || of.asked) return;
    of.asked = "asking";
    const asking = ++of.asking;
    const current = () => of === run && of.asked === "asking" && of.asking === asking;
    lookLater();
    const ran = of.talk !== null;
    let ok = false;
    try {
      ok = (await (await getApi()).talk_end()).ok;
    } catch {
      // not asked
    }
    if (!current()) return;
    if (ok) {
      of.asked = "taken";
      return lookLater();
    }
    if (ran) await look(); // it may have ended by itself
    if (!current()) return;
    of.asked = "";
    if (!of.talk) return;
    if (ran) dropWish(of);
    else await askEnd(of); // it opened meanwhile
  }

  function hear(next: TalkState) {
    known = ++count;
    const chatId = run?.talk?.chat_id;
    const another = Boolean(chatId && next.chat_id && next.chat_id !== chatId);
    // an end may be an earlier talk's, come late, so Python is asked
    if (next.state === "ended" || another) {
      if (run) void look();
      return;
    }
    const news = run === null;
    if (run) run.skipping = false;
    settle(next);
    if (news) void look(); // or the last word of one that is over
  }

  async function begin(chatId: string | null, save: boolean): Promise<TalkReply | null> {
    const now = begun(true);
    over = null;
    changed();
    const givenUp = new Promise<undefined>((resolve) => {
      now.giveUp = () => resolve(undefined);
    });
    let reply: TalkReply | null = null; // null: it could not be asked, so whether it runs is looked up
    for (;;) {
      const asked = getApi()
        .then((api) => api.talk_start(chatId, save))
        .catch(() => null);
      const came = await Promise.race([asked, givenUp]);
      if (came === undefined) {
        void asked.then(look); // it may start after all
        return now.listened ? null : { ok: false };
      }
      reply = came;
      const taken = reply?.reason === "busy" && Date.now() - endedAt < LETS_GO_MS;
      if (!taken || now.wish || now.once) break;
      await wait(AGAIN_MS);
      if (now.wish || now.once) {
        reply = { ok: false, reason: "ended" };
        break;
      }
    }
    let read = await look();
    for (let tries = 0; reply === null && !read && !now.talk && tries < 5; tries++) {
      await wait(AGAIN_MS);
      read = await look();
    }
    now.pending = false;
    if (now === run && reply?.ok && !read && !now.talk) {
      const id = reply.chat?.id ?? chatId ?? "";
      settle({ state: "listening", chat_id: id, mic: "", ended: "", problem: "", seconds: 0 });
    }
    closeIfOver();
    changed();
    if (reply === null) return now.listened ? null : { ok: false };
    return reply.ok ? null : reply;
  }

  /** The owner pressed Talk. Null once it runs, or when the press was given up; else Python's
   *  refusal. Pressed while the last talk closes, it waits for that; pressed again, it no longer
   *  does. */
  async function start(chatId: string | null, save: boolean): Promise<TalkReply | null> {
    if (press) {
      giveUpPress();
      changed();
      return null;
    }
    if (!run) return begin(chatId, save);
    if (run.talk && run.wish !== "leave") return null; // it shows
    if (!run.wish) {
      run.once = true;
      return null;
    }
    return new Promise((answer) => {
      press = { chatId, save, answer };
      changed();
    });
  }

  function end() {
    giveUpPress();
    if (run && !run.wish) {
      run.wish = "end";
      void askEnd(run);
    }
    changed();
  }

  /** The page shows something else now, so the talk ends. `after`: something that ends it by
   *  itself, waited for first. */
  function leave(after?: Promise<unknown>) {
    giveUpPress();
    const now = run;
    if (now) {
      now.wish = "leave";
      now.follow = false;
      if (!after) void askEnd(now);
      else if (!now.asked) {
        now.asked = "waiting";
        const ask = () => {
          if (now.asked === "waiting") now.asked = "";
          void askEnd(now);
        };
        after.then(ask, ask);
      }
    }
    changed();
  }

  /** Cut the answer off. The state that follows says it is done. */
  function skip() {
    const now = run;
    const state = now?.talk?.state;
    if (!now || (state !== "thinking" && state !== "speaking") || now.skipping || now.wish) return;
    now.skipping = true;
    changed();
    getApi()
      .then((api) => api.talk_skip())
      .catch(() => ({ ok: false }))
      .then(({ ok }) => {
        if (ok) return;
        now.skipping = false;
        changed();
      });
  }

  /** A typed turn; false when it was not taken. */
  async function say(text: string): Promise<boolean> {
    try {
      return (await (await getApi()).talk_say(text)).ok;
    } catch {
      return false;
    }
  }

  /** The line about the last talk's end has had its time. */
  function forget() {
    over = null;
    changed();
  }

  function watch() {
    const comesBack = () => {
      if (document.visibilityState === "visible") void look();
    };
    watching = true;
    document.addEventListener("visibilitychange", comesBack);
    const off = onEvent("talk.state", (payload) => hear(payload as TalkState));
    void look();
    lookLater();
    return () => {
      watching = false;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", comesBack);
      off();
    };
  }

  return { watch, start, end, leave, skip, say, forget };
}

export function useTalk() {
  const [{ run, waiting, over, endings }, draw] = useState<View>({ run: null, waiting: false, over: null, endings: 0 });
  const [{ watch, ...asks }] = useState(() => following(draw));
  useEffect(() => watch(), [watch]);
  const talk = run?.talk ?? null;
  return {
    /** The talk the page shows; null for none, and for one that was left and is `closing`. */
    state: run?.wish === "leave" ? null : talk,
    /** Talk was pressed, and it is not known yet whether it starts. */
    starting: waiting || (run !== null && run.pending && !run.wish),
    /** That press waits for the last talk to close: pressing again gives it up. */
    waiting,
    /** End talk was pressed, and it has not ended yet. */
    ending: run?.wish === "end" && talk !== null,
    /** A talk was left, and its microphone is not off yet. */
    closing: run?.wish === "leave" && talk !== null,
    skipping: run?.skipping ?? false,
    /** The page may go to the talk's chat: it was started here, or ran as the window opened, and
     *  was not left. Any other shows over whatever is open. */
    follow: run?.follow ?? false,
    /** How the last talk ended, once it had listened; until the next one, or `forget`. */
    over,
    /** How many have ended here: each may have left more in its chat than was told. */
    endings,
    ...asks,
  };
}

export type Talk = ReturnType<typeof useTalk>;
