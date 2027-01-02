// A talk, for the window (evra.services.talk). What Python last said of it, by `talk.state`,
// `talk_state` or the answer to `talk_start`, is what shows. What the owner asked of it (its wish)
// is kept on the talk itself and goes with it, so nothing of one talk can hide or hold back the
// next; and a wish that Python doesn't carry out is dropped, which brings the strip back. Events
// may come late, twice or never, and a call may never be answered, so Python is asked again for as
// long as a talk is about, and nothing waits for an answer without end.
// It lives as long as the window, and only `start` ever turns the microphone on.
import { useEffect, useState } from "react";
import { type ChatMode, getApi, onEvent, type TalkReply, type TalkState } from "@/bridge";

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
  /** The chat Talk was pressed in; null for a new one, or a talk that was found. */
  chatId: string | null;
  /** Python's last word on it while it runs; null before it opens. */
  talk: TalkState | null;
  /** `talk_start` has not answered. Until it does, or the talk has been and gone, an end may be the
   *  talk's before. */
  pending: boolean;
  /** One pressed before this, given up and not answered: the talk that opens may be its. */
  older: Run | null;
  /** No answer came, so far or ever: it may still open. */
  unanswered: boolean;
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
  /** It ran on after an end was asked for: it is shown until it is over, left or not. */
  ignored: boolean;
  /** Which time of asking this is: the answer to one given up says nothing. */
  asking: number;
  /** Looks since that found it still running. */
  looks: number;
  /** Its press is held while the talk of the one before ends. */
  madeWay: boolean;
  /** Whether a new chat is to be kept. */
  save: boolean;
  /** The side the owner picked by hand; null for the one in Settings. */
  mode: ChatMode | null;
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
  /** The side the owner picked by hand; null for the one in Settings. */
  mode: ChatMode | null;
  answer: (reply: Promise<TalkReply | null> | null) => void;
  answered: Promise<TalkReply | null>;
}

interface View {
  run: Pick<Run, "talk" | "pending" | "wish" | "skipping" | "follow"> | null;
  /** The talk runs, and shows. */
  shown: boolean;
  goes: boolean;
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

/** Whether the owner sees it: one that was left hides while it closes, unless it ignored that. */
const shows = (run: Run | null) => run !== null && run.talk !== null && (run.wish !== "leave" || run.ignored);

/** Follows the talks, one after another, and draws each change. */
function following(draw: (view: View) => void) {
  let run: Run | null = null;
  /** The last one whose `talk_start` was given up, or failed: a talk found next is that one, late. */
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
    const view: View = {
      run: run && { talk, pending, wish, skipping, follow },
      shown: shows(run),
      goes: follow && wish === "" && !run?.ignored && !(pending && run?.older), // whose talk it is may not be known yet
      waiting: press !== null,
      over,
      endings,
    };
    if (same(view, drawn)) return;
    drawn = view;
    draw(view);
  }

  function begun(pending: boolean, chatId: string | null = null, save = true, mode: ChatMode | null = null): Run {
    const older = pending ? late : null;
    late = null;
    run = {
      chatId, older, talk: null, pending, unanswered: pending, giveUp: () => {}, follow: pending || !looked, once: false, wish: "", asked: "",
      ignored: false, madeWay: false, save, mode, asking: 0, looks: 0, blanks: 0, opened: false, listened: false, skipping: false,
    };
    lookLater();
    return run;
  }

  /** The talk whose start was given up opens after all, with what was asked of it since: to end, if
   *  the owner was told that it couldn't start. */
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

  /** Holds a press on Talk until the talk that runs is over. */
  function hold(chatId: string | null, save: boolean, mode: ChatMode | null): Promise<TalkReply | null> {
    let answer: Press["answer"] = () => {};
    const answered = new Promise<TalkReply | null>((resolve) => {
      answer = resolve;
    });
    press = { chatId, save, mode, answer, answered };
    return answered;
  }

  /** What became of a talk that couldn't start, as the owner is told: it is not to open later. */
  function unwanted(of: Run) {
    of.wish = "leave";
    of.follow = false;
  }

  /** While one press waits for its answer, the talk of the one before opens: it ends, and this press
   *  is held until it has. */
  function makeWay(now: Run) {
    if (now.wish) return;
    unwanted(now);
    now.madeWay = true;
    if (!press) void hold(now.chatId, now.save, now.mode);
    void askEnd(now);
  }

  /** The one before was over in time, and this talk is the one the held press asked for. */
  function itsOwn(now: Run) {
    if (!now.madeWay || !press) return; // or the owner gave it up meanwhile
    giveUpPress();
    now.madeWay = false;
    now.wish = now.asked = "";
    now.follow = true;
  }

  /** Whether a talk in this chat can be the one of this press, and not of the one before. */
  function canBe(now: Run, chatId: string): boolean {
    if (!now.pending || !now.older) return true;
    return now.chatId === null ? chatId === "" || chatId !== now.older.chatId : chatId === now.chatId;
  }

  /** The run is over once Python has answered the press, and says that no talk runs. */
  function closeIfOver() {
    if (!run || run.pending || run.talk) return;
    late = run.unanswered ? run : run.older?.unanswered ? run.older : null;
    run = null;
    lookLater();
    const next = press;
    press = null;
    next?.answer(begin(next.chatId, next.save, next.mode));
  }

  /** Wait no longer for `talk_start`. */
  function giveUpStart(of: Run) {
    of.pending = false;
    if (!of.listened && !of.wish) unwanted(of);
    of.giveUp();
    closeIfOver();
  }

  function settle(next: TalkState | null) {
    if (next && next.state !== "ended") {
      const now = run ?? revived() ?? begun(false);
      if (!now.talk && now.chatId !== null && next.chat_id === now.chatId && now.chatId !== now.older?.chatId) itsOwn(now);
      // an end asked for before it opened may have been taken by another talk
      if (!now.talk && now.asked !== "waiting") now.asked = "";
      if (!same(now.talk, next)) {
        now.talk = next;
        now.skipping = false;
      }
      now.opened = true;
      now.blanks = 0;
      if (next.state !== "opening") now.listened = true;
      if (now.wish) void askEnd(now);
      else if (!canBe(now, next.chat_id)) makeWay(now);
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
    if (!watching || (!run && !late && answered)) return;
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
    of.ignored = true;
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

  async function begin(chatId: string | null, save: boolean, mode: ChatMode | null = null): Promise<TalkReply | null> {
    const now = begun(true, chatId, save, mode);
    over = null;
    changed();
    const givenUp = new Promise<undefined>((resolve) => {
      now.giveUp = () => resolve(undefined);
    });
    let reply: TalkReply | null = null; // null: it could not be asked, so whether it runs is looked up
    for (;;) {
      const asked = getApi()
        .then((api) => api.talk_start(chatId, save, mode))
        .catch(() => null);
      const came = await Promise.race([asked, givenUp]);
      if (came === undefined) {
        void asked.then(async (answer) => {
          // it may have started after all; once Python has answered and been looked at, it can't
          if (!(await look()) || !answer) return;
          now.unanswered = false;
          if (late === now) late = null;
        });
        if (press && now.madeWay) return press.answered;
        return now.listened ? null : { ok: false };
      }
      reply = came;
      if (now.madeWay) break;
      const taken = reply?.reason === "busy" && Date.now() - endedAt < LETS_GO_MS;
      if (!taken || now.wish || now.once) break;
      await wait(AGAIN_MS);
      if (now.wish || now.once) {
        reply = { ok: false, reason: "ended" };
        break;
      }
    }
    if (now === run && reply?.ok) itsOwn(now);
    let read = await look();
    for (let tries = 0; reply === null && !read && !now.talk && tries < 5; tries++) {
      await wait(AGAIN_MS);
      read = await look();
    }
    now.pending = false;
    if (now === run && reply && !reply.ok && now.older && now.talk) makeWay(now);
    if (now === run && reply?.ok && !read && !now.talk) {
      const id = reply.chat?.id ?? chatId ?? "";
      settle({ state: "listening", chat_id: id, mic: "", ended: "", problem: "", searching: false, mode: mode ?? "general", seconds: 0 });
    }
    const held = now.madeWay ? (press?.answered ?? Promise.resolve(null)) : null;
    if (reply) now.unanswered = false;
    else if (!now.talk && !now.listened) unwanted(now);
    closeIfOver();
    changed();
    if (held) return held;
    if (reply === null) return now.listened ? null : { ok: false };
    return reply.ok ? null : reply;
  }

  /** The owner pressed Talk. Null once it runs, or when the press was given up; else Python's
   *  refusal. Pressed while the last talk closes, it waits for that; pressed again, it no longer
   *  does. */
  async function start(chatId: string | null, save: boolean, mode: ChatMode | null = null): Promise<TalkReply | null> {
    if (press) {
      giveUpPress();
      changed();
      return null;
    }
    if (!run) return begin(chatId, save, mode);
    if (shows(run)) return null;
    if (!run.wish) {
      run.once = true;
      return null;
    }
    const answered = hold(chatId, save, mode);
    changed();
    return answered;
  }

  function end() {
    giveUpPress();
    if (late) unwanted(late);
    if (run && (!run.wish || shows(run))) {
      run.wish = "end";
      void askEnd(run);
    }
    changed();
  }

  /** The page shows something else now, so the talk ends. `after`: something that ends it by
   *  itself, waited for first. */
  function leave(after?: Promise<unknown>) {
    giveUpPress();
    if (late) unwanted(late);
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

  /** The switch: it moves once Python has taken it, as its next state says. */
  function setMode(mode: ChatMode) {
    void getApi()
      .then((api) => api.talk_mode(mode))
      .catch(() => undefined);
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

  return { watch, start, end, leave, skip, say, setMode, forget };
}

export function useTalk() {
  const [{ run, shown, goes, waiting, over, endings }, draw] = useState<View>({
    run: null,
    shown: false,
    goes: false,
    waiting: false,
    over: null,
    endings: 0,
  });
  const [{ watch, ...asks }] = useState(() => following(draw));
  useEffect(() => watch(), [watch]);
  const talk = run?.talk ?? null;
  return {
    /** The talk the page shows; null for none, and for one that was left and is `closing`. */
    state: shown ? talk : null,
    /** Talk was pressed, and it is not known yet whether it starts. */
    starting: waiting || (run !== null && run.pending && !run.wish && !run.talk),
    /** That press waits for the last talk to close: pressing again gives it up. */
    waiting,
    /** End talk was pressed, and it has not ended yet. */
    ending: run?.wish === "end" && talk !== null,
    /** A talk was left, and its microphone is not off yet. */
    closing: talk !== null && !shown,
    skipping: run?.skipping ?? false,
    /** It is this page's: it was started here, or ran as the window opened, and was not left. Any
     *  other shows over whatever is open. */
    follow: run?.follow ?? false,
    /** And the page may go to its chat now. */
    goes,
    /** How the last talk ended, once it had listened; until the next one, or `forget`. */
    over,
    /** How many have ended here: each may have left more in its chat than was told. */
    endings,
    ...asks,
  };
}

export type Talk = ReturnType<typeof useTalk>;
