// The Assistant page's state (Task 12): the chats, the open chat and the starters. Python writes
// an answer as events: `assistant.delta` adds the next piece of a General answer's text,
// `assistant.updated` gives the whole message (a stage, Stop, the stored outcome), and
// `chats.changed` follows once the reply is over. Neither events nor `open_chat` carry an ordering
// token, so the hook keeps the newest copy of every message it has heard of: a final copy beats a
// later live one, a piece of text for an answer that is over is dropped, and pieces that come
// before the reply to `ask` wait for their message.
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
} from "@/bridge";

/** A chat deleted shows so, with Undo, this long before it goes (as a tick does). */
const REMOVE_HOLD_MS = 5_000;

const FINAL: ReadonlySet<MessageState> = new Set(["answered", "not_found", "unchecked", "stopped", "failed", "removed"]);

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

/** For one message: a final copy beats a later live one (as `later` in questions.ts). */
function later(known: ChatMessage, incoming: ChatMessage): ChatMessage {
  return isFinal(known) && !isFinal(incoming) ? known : incoming;
}

/** The messages with `message` in its place, or after them when they don't have it yet. */
function placed(messages: ChatMessage[], message: ChatMessage): ChatMessage[] {
  return messages.some((m) => m.id === message.id)
    ? messages.map((m) => (m.id === message.id ? message : m))
    : [...messages, message];
}

/** An answer about to be written again, as Python resets it: asking, with nothing of the last. */
function anew(answer: ChatMessage): ChatMessage {
  return {
    ...answer,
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
  /** The chat shown; null for a new one. */
  const openId = useRef<string | null>(null);
  /** Chats asked to open so far: only the newest one's snapshot lands. */
  const opens = useRef(0);
  /** The newest copy of every message this window has heard of. */
  const copies = useRef(new Map<string, ChatMessage>());
  /** Text for answers not heard of yet: pieces that came before the reply to asking. */
  const early = useRef(new Map<string, string>());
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

  /** A message as Python sent it: its text has every piece sent before it. */
  const hear = useCallback(
    (incoming: ChatMessage) => {
      early.current.delete(incoming.id);
      const known = copies.current.get(incoming.id);
      const next = known ? later(known, incoming) : incoming;
      if (next !== known) put(next);
    },
    [put],
  );

  /** A message as a reply to asking gave it. Python built it before its answer started, so a
   *  copy heard since wins, and pieces heard before it follow its text. */
  const adopt = useCallback((message: ChatMessage): ChatMessage => {
    const known = copies.current.get(message.id);
    if (known) return known;
    const text = early.current.get(message.id) ?? "";
    early.current.delete(message.id);
    const adopted = text ? { ...message, text: message.text + text } : message;
    copies.current.set(adopted.id, adopted);
    return adopted;
  }, []);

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
      const shownQuestion = adopt(question);
      const shownAnswer = adopt(answer);
      if (openId.current === askedIn) {
        openId.current = chat.id;
        setOpen((o) => {
          const same = o !== null && o.chat.id === chat.id;
          const messages = placed(placed(same ? o.messages : [], shownQuestion), shownAnswer);
          return { chat, messages, meter: same ? o.meter : null };
        });
      }
      void refreshChats(); // the chat now leads the list, writing
      return null;
    },
    [adopt, refreshChats],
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
  // at once, so what Python sends of the new answer lands (a final copy would hold it back); a
  // refusal leaves it as it was.
  const regenerate = useCallback(
    async (messageId: string, steer: Steer) => {
      const old = copies.current.get(messageId);
      const fresh = old && anew(old);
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

  // Stop shows at once: the answer stopped, with the text it has. Python's stored copy replaces
  // it when it lands; a refusal (the answer was being stored) leaves that copy to settle it.
  const stop = useCallback(
    (messageId: string) => {
      const known = copies.current.get(messageId);
      if (known && !isFinal(known)) put({ ...known, state: "stopped", reason: "stopped", stage: null });
      getApi()
        .then((api) => api.stop_reply(messageId))
        .catch(() => {
          // the next event settles it
        });
    },
    [put],
  );

  // A chat as Python reads it now (null: a new chat). The copies heard meanwhile are laid over it,
  // and a question asked since Python read it stays.
  const openChat = useCallback(
    async (id: string | null) => {
      const asked = ++opens.current;
      if (id === null) {
        openId.current = null;
        setOpen(null);
        return;
      }
      let snapshot: OpenChat | null;
      try {
        snapshot = await (await getApi()).open_chat(id);
      } catch {
        return; // the chat shown stays
      }
      if (asked !== opens.current) return; // another chat was opened since
      if (!snapshot) {
        openId.current = null; // gone: a new chat
        setOpen(null);
        void refreshChats();
        return;
      }
      const { chat, meter } = snapshot;
      const messages = snapshot.messages.map((message) => {
        early.current.delete(message.id);
        const known = copies.current.get(message.id);
        const next = known ? later(known, message) : message;
        copies.current.set(next.id, next);
        return next;
      });
      openId.current = chat.id;
      setOpen((o) => {
        const read = new Set(messages.map((m) => m.id));
        const since = o !== null && o.chat.id === chat.id ? o.messages.filter((m) => !read.has(m.id)) : [];
        return { chat, messages: [...messages, ...since], meter };
      });
    },
    [refreshChats],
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
      onEvent("assistant.delta", (payload) => {
        const { message_id, text } = payload as AssistantDelta;
        const known = copies.current.get(message_id);
        if (!known) early.current.set(message_id, (early.current.get(message_id) ?? "") + text);
        else if (!isFinal(known)) put({ ...known, text: known.text + text }); // else late: dropped
      }),
      onEvent("assistant.updated", (payload) => hear((payload as AssistantUpdated).message)),
      onEvent("chats.changed", () => void refreshChats()),
    ];
    void refreshChats();
    readStarters();
    return () => {
      offs.forEach((off) => off());
      timers.forEach((timer) => window.clearTimeout(timer));
      timers.clear();
    };
  }, [put, hear, refreshChats, readStarters]);

  return {
    /** Null until Python has listed them. */
    chats,
    /** Null for a new chat. */
    open,
    openChat,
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
