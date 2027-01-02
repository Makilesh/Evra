// The Assistant page's state (Task 12): the chats, the open chat and the starters. Python writes
// an answer as events: `assistant.delta` adds the next piece of a General answer's text,
// `assistant.updated` gives the whole message (a stage, Stop, the stored outcome), and
// `chats.changed` follows once the reply is over. Every live event carries the next count of its
// reply (`seq`), and a live copy says how many it reflects, so the hook keeps the newest copy of
// every message it has heard of: a final copy beats a live one, of two live copies the one further
// on wins, and a piece of text lands only as the next count: one already in the copy is dropped,
// one ahead of its turn (or for a message not heard of yet) waits. A talk's turns come as
// `talk.turn`, and their answers as whole messages.
import { useCallback, useEffect, useRef, useState } from "react";
import {
  getApi,
  onEvent,
  type AssistantDelta,
  type AssistantRefusal,
  type AssistantReply,
  type AssistantUpdated,
  type ChatMessage,
  type ChatMode,
  type ChatSummary,
  type ContinueReply,
  type MessageState,
  type OpenChat,
  type Preset,
  type Starters,
  type Steer,
  type TalkTurn,
} from "@/bridge";

/** A chat deleted shows so, with Undo, this long before it goes (as a tick does). */
const REMOVE_HOLD_MS = 5_000;

const FINAL: ReadonlySet<MessageState> = new Set(["answered", "not_found", "unchecked", "stopped", "failed", "removed", "cut", "skipped"]);

/** Over: stored, stopped or failed. Until then (sent, asking, streaming) a message is live. */
export function isFinal(message: ChatMessage): boolean {
  return FINAL.has(message.state);
}

/** Why Python did not take a question, and the chat whose answer holds the slot when it says. */
export interface AssistantRefused {
  reason: AssistantRefusal;
  busyChat?: { id: string; title: string };
}

export interface AskOptions {
  mode: ChatMode;
  save: boolean;
  preset?: Preset;
  personId?: string;
}

/** For one message: a final copy beats a live one, and of two finals the incoming wins; of two
 *  live copies, the one that reflects more of the reply's events, a tie to the incoming. A
 *  question only ever grows, as its owner goes on speaking. */
function later(known: ChatMessage, incoming: ChatMessage): ChatMessage {
  if (incoming.role === "user") return incoming.text.length < known.text.length ? known : incoming;
  if (isFinal(incoming)) return incoming;
  if (isFinal(known)) return known;
  return incoming.seq >= known.seq ? incoming : known;
}

/** A delta's text, waiting for its turn: the copy it follows has the seq one less. */
interface Piece {
  seq: number;
  text: string;
}

/** `copy` with the pieces that follow it added in turn, and the pieces left waiting. A live copy
 *  drops the pieces it already reflects; a final one keeps none, as no piece follows it. */
function caughtUp(copy: ChatMessage, pieces: Piece[]): [ChatMessage, Piece[]] {
  if (isFinal(copy)) return [copy, []];
  let next = copy;
  const left: Piece[] = [];
  for (const piece of [...pieces].sort((a, b) => a.seq - b.seq)) {
    if (piece.seq === next.seq + 1) next = { ...next, seq: piece.seq, text: next.text + piece.text };
    else if (piece.seq > next.seq) left.push(piece);
  }
  return [next, left];
}

/** The messages with `message` in its place, or after them when they don't have it yet. */
function placed(messages: ChatMessage[], message: ChatMessage): ChatMessage[] {
  return messages.some((m) => m.id === message.id)
    ? messages.map((m) => (m.id === message.id ? message : m))
    : [...messages, message];
}

/** An answer about to be written again, as Python resets it: asking, with nothing of the last,
 *  its count back at 0 for the new reply. */
function anew(answer: ChatMessage): ChatMessage {
  return {
    ...answer,
    seq: 0,
    state: "asking",
    text: "",
    reason: null,
    stage: null,
    stages: [],
    coverage: null,
    points: [],
    lists: [],
    ask: null,
    choices: [],
    chips: [],
    offer: null,
    dropped: 0,
    cpu: false,
    model: null,
    spoken: false,
    tasks: [],
  };
}

/** The typed words that a turn's question holds: the first of them, in a row, that it begins or
 *  ends with. In its middle they may be anyone's: "no" is in "There is no time". */
function heldIn(text: string, typed: ChatMessage[]): ChatMessage[] {
  const question = ` ${text.trim()} `;
  for (let from = 0; from < typed.length; from++) {
    for (let to = typed.length; to > from; to--) {
      const run = typed.slice(from, to);
      const words = ` ${run.map((m) => m.text).join(" ")} `;
      const first = question.startsWith(words);
      if (!first && !question.endsWith(words)) continue;
      // and what stands at its end, when they began it
      return first ? [...run, ...heldIn(question.slice(words.length), typed.slice(to))] : run;
    }
  }
  return [];
}

/** Words typed in a talk, as the question they become once stored. */
function typedMessage(id: string, text: string): ChatMessage {
  return {
    id,
    chat_id: "",
    role: "user",
    mode: "general",
    kind: null,
    state: "sent",
    text,
    created_at: Date.now(),
    reason: null,
    sources: [],
    searches: [],
    skipped: [],
    stage: null,
    stages: [],
    coverage: null,
    points: [],
    lists: [],
    ask: null,
    choices: [],
    chips: [],
    offer: null,
    dropped: 0,
    cpu: false,
    model: null,
    seq: 0,
    spoken: false,
    tasks: [],
  };
}

function refusal(reply: AssistantReply): AssistantRefused {
  const reason = reply.reason ?? "busy";
  return reply.busy_chat ? { reason, busyChat: reply.busy_chat } : { reason };
}

/** A bridge that couldn't be asked reads as busy, as the Ask tab's question does. */
const UNASKED: AssistantReply = { ok: false, reason: "busy" };

const hasStarters = (reply: Starters | Record<string, never>): reply is Starters => "promised_this_week" in reply;

export function useAssistant() {
  const [chats, setChats] = useState<ChatSummary[] | null>(null);
  const [open, setOpen] = useState<OpenChat | null>(null);
  const [starters, setStarters] = useState<Starters | null>(null);
  const [removing, setRemoving] = useState<string[]>([]);
  /** Words typed in a talk whose turn hasn't come: they wait for all that was said before them. */
  const [typed, setTyped] = useState<ChatMessage[]>([]);
  const typing = useRef(typed); // the same, for events
  const typedSoFar = useRef(0);
  /** The turns talks have told of, oldest first: a chat read meanwhile may lack the last ones. */
  const turns = useRef<{ chatId: string; ids: string[] }[]>([]);
  /** The chat shown; null for a new one. */
  const openId = useRef<string | null>(null);
  /** Chats asked to open so far: only the newest one's snapshot lands. */
  const opens = useRef(0);
  /** The newest copy of every message this window has heard of. */
  const copies = useRef(new Map<string, ChatMessage>());
  /** Pieces of text waiting for their turn, by message: ahead of the copy, or before any copy. */
  const waiting = useRef(new Map<string, Piece[]>());
  /** Listings of the chats asked for, and the newest one shown: an older one answers late. */
  const listingsAsked = useRef(0);
  const listingShown = useRef(0);
  /** Chats held for Undo, with the timer that deletes each. */
  const holds = useRef(new Map<string, number>());

  /** A message's copy, shown at once where the open chat has it. */
  const put = useCallback((message: ChatMessage) => {
    copies.current.set(message.id, message);
    setOpen((o) =>
      o !== null && o.messages.some((m) => m.id === message.id) ? { ...o, messages: placed(o.messages, message) } : o,
    );
  }, []);

  /** A copy chosen for its message, with the pieces waiting for it added in turn. */
  const settled = useCallback((copy: ChatMessage): ChatMessage => {
    const [next, left] = caughtUp(copy, waiting.current.get(copy.id) ?? []);
    if (left.length > 0) waiting.current.set(copy.id, left);
    else waiting.current.delete(copy.id);
    copies.current.set(next.id, next);
    return next;
  }, []);

  /** A message as a view gave it (an event, a reply to asking, a snapshot): chosen against the
   *  copy known, then caught up. A reply's copy counts 0, as Python built it before the reply. */
  const land = useCallback(
    (incoming: ChatMessage): ChatMessage => {
      const known = copies.current.get(incoming.id);
      return settled(known ? later(known, incoming) : incoming);
    },
    [settled],
  );

  const setTypedNow = useCallback((next: ChatMessage[]) => {
    typing.current = next;
    setTyped(next);
  }, []);

  /** The typed words a question stores are not shown twice. Python joins them to what else was said
   *  in the turn, in order; said aloud, the very same words are another turn's. */
  const taken = useCallback(
    (question: ChatMessage): boolean => {
      if (question.role !== "user" || typing.current.length === 0) return false;
      const known = copies.current.get(question.id)?.text ?? "";
      const added = question.text.startsWith(known) ? question.text.slice(known.length) : question.text;
      if (question.spoken && !known && typing.current.some((m) => m.text === added)) return false;
      const held = heldIn(added, typing.current);
      if (held.length === 0) return false;
      setTypedNow(typing.current.filter((m) => !held.includes(m)));
      return true;
    },
    [setTypedNow],
  );

  /** A message as Python sent it in an event. */
  const hear = useCallback(
    (incoming: ChatMessage) => {
      const known = copies.current.get(incoming.id);
      const next = land(incoming);
      if (next !== known) put(next);
    },
    [land, put],
  );

  /** A delta: it lands as the copy's next count. One the copy has, or for an answer that is
   *  over, is dropped; one ahead of its turn, or for a message not heard of yet, waits. */
  const append = useCallback(
    ({ message_id, seq, text }: AssistantDelta) => {
      const known = copies.current.get(message_id);
      if (known && (isFinal(known) || seq <= known.seq)) return;
      waiting.current.set(message_id, [...(waiting.current.get(message_id) ?? []), { seq, text }]);
      if (!known) return;
      const next = settled(known);
      if (next !== known) put(next);
    },
    [settled, put],
  );

  const refreshChats = useCallback(async () => {
    const read = ++listingsAsked.current;
    let found: ChatSummary[];
    try {
      found = await (await getApi()).list_chats();
    } catch {
      return; // the list stays as it was; the next change lists them again
    }
    if (read < listingShown.current) return; // a newer listing is shown already
    listingShown.current = read;
    setChats(found);
    // The open chat's head follows the list: a proposed title, the end of its reply.
    setOpen((o) => {
      const chat = o && found.find((c) => c.id === o.chat.id);
      return o && chat ? { ...o, chat } : o;
    });
  }, []);

  /** Asked: the question and its answer show in the chat they were asked in while it is the one
   *  shown (a new chat becomes the one Python made). Refused: why. */
  const landed = useCallback(
    (reply: AssistantReply, askedIn: string | null): AssistantRefused | null => {
      const { chat, question, answer } = reply;
      if (!reply.ok || !chat || !question || !answer) return refusal(reply);
      const shownQuestion = land(question);
      const shownAnswer = land(answer);
      if (openId.current === askedIn) {
        openId.current = chat.id;
        setOpen((o) => {
          const same = o !== null && o.chat.id === chat.id;
          const messages = placed(placed(same ? o.messages : [], shownQuestion), shownAnswer);
          return { chat, messages, meter: same ? o.meter : null, note_id: same ? o.note_id : null };
        });
      }
      void refreshChats(); // the chat now leads the list, writing
      return null;
    },
    [land, refreshChats],
  );

  const ask = useCallback(
    async (text: string, o: AskOptions): Promise<AssistantRefused | null> => {
      const askedIn = openId.current;
      let reply = UNASKED;
      try {
        const api = await getApi();
        reply = await api.ask_assistant(askedIn, o.mode, text, o.save, o.preset ?? null, o.personId ?? null);
      } catch {
        // refused below
      }
      return landed(reply, askedIn);
    },
    [landed],
  );

  const choose = useCallback(
    async (messageId: string, what: "choice" | "chip", index: number, label: string) => {
      const askedIn = copies.current.get(messageId)?.chat_id ?? openId.current;
      let reply = UNASKED;
      try {
        reply = await (await getApi()).choose(messageId, what, index, label);
      } catch {
        // refused below
      }
      return landed(reply, askedIn);
    },
    [landed],
  );

  // The chat's last General answer, written again in its place under the same id. It shows anew
  // at once, counting from 0 for the new reply with no piece of the old one waiting, so what
  // Python sends of the new answer lands (a final copy would hold it back); a refusal leaves it
  // as it was.
  const regenerate = useCallback(
    async (messageId: string, steer: Steer) => {
      const old = copies.current.get(messageId);
      const fresh = old && anew(old);
      waiting.current.delete(messageId);
      if (fresh) put(fresh);
      let reply = UNASKED;
      try {
        reply = await (await getApi()).regenerate(messageId, steer);
      } catch {
        // refused below
      }
      if (!reply.ok && old && copies.current.get(messageId) === fresh) put(old);
      return landed(reply, old?.chat_id ?? openId.current);
    },
    [put, landed],
  );

  // Stop shows at once: the answer stopped, with the text and the count it has. Python's stopped
  // view replaces it when it lands; a refusal (the answer was being stored) leaves the stored copy
  // to settle it.
  const stop = useCallback(
    (messageId: string) => {
      const known = copies.current.get(messageId);
      if (known && !isFinal(known)) put(settled({ ...known, state: "stopped", reason: "stopped", stage: null }));
      getApi()
        .then((api) => api.stop_reply(messageId))
        .catch(() => {
          // the next event settles it
        });
    },
    [settled, put],
  );

  // A chat as Python reads it now (null: a new chat). Each message lands against the copy heard
  // meanwhile, its waiting pieces after it, and a question asked since Python read the chat stays.
  const read = useCallback(
    async (id: string, asked: number, again = false) => {
      const told = turns.current.length;
      let snapshot: OpenChat | null;
      try {
        snapshot = await (await getApi()).open_chat(id);
      } catch {
        return; // the chat shown stays
      }
      if (asked !== opens.current || (again && openId.current !== id)) return; // another chat was opened since
      if (!snapshot) {
        openId.current = null; // gone: a new chat
        setOpen(null);
        void refreshChats();
        return;
      }
      const { chat, meter, note_id } = snapshot;
      snapshot.messages.forEach(taken);
      const messages = snapshot.messages.map(land);
      for (const turn of turns.current.slice(told)) {
        if (turn.chatId !== chat.id) continue;
        for (const messageId of turn.ids) {
          const copy = copies.current.get(messageId);
          if (copy && !messages.some((m) => m.id === messageId)) messages.push(copy);
        }
      }
      openId.current = chat.id;
      setOpen((o) => {
        const read = new Set(messages.map((m) => m.id));
        const since = o !== null && o.chat.id === chat.id ? o.messages.filter((m) => !read.has(m.id)) : [];
        return { chat, messages: [...messages, ...since], meter, note_id };
      });
    },
    [land, taken, refreshChats],
  );

  const openChat = useCallback(
    async (id: string | null) => {
      const asked = ++opens.current;
      if (id === null || id !== openId.current) setTypedNow([]); // they stay with their talk's chat
      if (id !== null) return read(id, asked);
      openId.current = null;
      setOpen(null);
    },
    [read, setTypedNow],
  );

  /** The chat a talk runs in, opened with what was typed while it started. */
  const showTalk = useCallback((id: string) => read(id, ++opens.current), [read]);

  /** The open chat as Python has it now: what the window wasn't told is in it. A chat being opened
   *  meanwhile goes first. */
  const reread = useCallback(async () => {
    if (openId.current !== null) await read(openId.current, opens.current, true);
  }, [read]);

  // A talk's turn: a new one, or one whose question has grown.
  const hearTurn = useCallback(
    ({ chat_id, question, answer }: TalkTurn) => {
      const wasTyped = taken(question);
      const shownQuestion = land(question);
      const shownAnswer = land(answer);
      turns.current.push({ chatId: chat_id, ids: [question.id, answer.id] });
      if (openId.current === chat_id) {
        setOpen((o) => o && { ...o, messages: placed(placed(o.messages, shownQuestion), shownAnswer) });
      } else if (wasTyped && openId.current === null) {
        void showTalk(chat_id); // the new chat those words made
      }
    },
    [taken, land, showTalk],
  );

  /** Words typed in a talk show at once; the function given back takes them away again. */
  const type = useCallback(
    (text: string) => {
      const id = `typed-${++typedSoFar.current}`;
      setTypedNow([...typing.current, typedMessage(id, text)]);
      return () => setTypedNow(typing.current.filter((m) => m.id !== id));
    },
    [setTypedNow],
  );

  const rename = useCallback(
    async (chatId: string, title: string) => {
      let ok = false;
      try {
        ok = (await (await getApi()).rename_chat(chatId, title)).ok;
      } catch {
        // not renamed
      }
      if (ok) void refreshChats();
      return ok;
    },
    [refreshChats],
  );

  // The hold is over: the chat leaves the list (the open one gives way to a new chat), then
  // Python deletes it, and the list is read again for what is left.
  const removeNow = useCallback(
    async (chatId: string) => {
      holds.current.delete(chatId);
      setRemoving((ids) => ids.filter((id) => id !== chatId));
      setChats((listed) => listed && listed.filter((chat) => chat.id !== chatId));
      if (openId.current === chatId) {
        opens.current++;
        openId.current = null;
        setOpen(null);
      }
      try {
        await (await getApi()).delete_chat(chatId);
      } catch {
        // the listing below shows what is left
      }
      void refreshChats();
    },
    [refreshChats],
  );

  const remove = useCallback(
    (chatId: string) => {
      if (holds.current.has(chatId)) return;
      holds.current.set(
        chatId,
        window.setTimeout(() => void removeNow(chatId), REMOVE_HOLD_MS),
      );
      setRemoving((ids) => [...ids, chatId]);
    },
    [removeNow],
  );

  const undoRemove = useCallback((chatId: string) => {
    const timer = holds.current.get(chatId);
    if (timer === undefined) return;
    window.clearTimeout(timer);
    holds.current.delete(chatId);
    setRemoving((ids) => ids.filter((id) => id !== chatId));
  }, []);

  // A new chat that carries this one's summary, opened.
  const continueChat = useCallback(
    async (chatId: string) => {
      let reply: ContinueReply;
      try {
        reply = await (await getApi()).continue_chat(chatId);
      } catch {
        return;
      }
      if (!reply.ok || !reply.chat) return;
      void refreshChats();
      await openChat(reply.chat.id);
    },
    [refreshChats, openChat],
  );

  // Which starters have something to show. The page reads them again as it opens.
  const readStarters = useCallback(() => {
    getApi()
      .then((api) => api.assistant_starters())
      .then((reply) => setStarters(hasStarters(reply) ? reply : null))
      .catch(() => {
        // the starters stay as they were
      });
  }, []);

  // Warms the model for the mode; Python does it at most once every 4 minutes a mode.
  const prepare = useCallback((mode: ChatMode) => {
    getApi()
      .then((api) => api.prepare_assistant(mode))
      .catch(() => {
        // a warm-up only: a question reports its own errors
      });
  }, []);

  useEffect(() => {
    const timers = holds.current;
    const offs = [
      onEvent("assistant.delta", (payload) => append(payload as AssistantDelta)),
      onEvent("assistant.updated", (payload) => hear((payload as AssistantUpdated).message)),
      onEvent("talk.turn", (payload) => hearTurn(payload as TalkTurn)),
      onEvent("promises.changed", () => void reread()), // the tasks shown under its turns
      onEvent("chats.changed", () => {
        void refreshChats();
        if (typing.current.length > 0) void reread(); // their turn may have come untold
      }),
    ];
    void refreshChats();
    readStarters();
    return () => {
      offs.forEach((off) => off());
      timers.forEach((timer) => window.clearTimeout(timer));
      timers.clear();
    };
  }, [append, hear, hearTurn, reread, refreshChats, readStarters]);

  return {
    /** Null until Python has listed them. */
    chats,
    /** Null for a new chat. */
    open,
    openChat,
    showTalk,
    reread,
    refreshChats,
    /** Words typed in a talk, after the open chat's messages until their turn comes. */
    typed,
    type,
    ask,
    stop,
    regenerate,
    choose,
    rename,
    remove,
    undoRemove,
    /** The chats held for Undo, before they are deleted. */
    removing,
    continueChat,
    /** Null until read, or when Python has no Assistant. */
    starters,
    readStarters,
    prepare,
  };
}

export type Assistant = ReturnType<typeof useAssistant>;
