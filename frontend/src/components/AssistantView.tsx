import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { onEvent, type ChatMode, type ChatSummary, type ItemStatus, type TalkReply } from "@/bridge";
import type { AnswerActions } from "@/components/AnswerRows";
import { AssistantBox, StarterButtons, type Asking } from "@/components/AssistantBox";
import { NoModel } from "@/components/NoModel";
import { AssistantThread } from "@/components/AssistantThread";
import { Banner } from "@/components/Banner";
import { ChatList } from "@/components/ChatList";
import { ChatIcon, PencilIcon, PlusIcon } from "@/components/icons";
import { DISPLAY_TITLE, InlineRefusal, RENAME_PENCIL, TITLE_INPUT } from "@/components/InlineEdit";
import { TalkElsewhere, TalkNeedsVoice, TalkStrip } from "@/components/TalkStrip";
import { chatTime, formatDuration } from "@/format";
import { cn } from "@/lib/utils";
import { assistantRefusalText, strings, talkRefusalText, talkStateText } from "@/strings";
import { isFinal, type Assistant, type AssistantRefused } from "@/useAssistant";
import { useInlineEdit } from "@/useInlineEdit";
import { useOwnerOllama } from "@/useOwnerOllama";
import type { ShownPromises } from "@/usePeople";
import type { Talk } from "@/useTalk";

interface AssistantViewProps {
  assistant: Assistant;
  talk: Talk;
  /** The title of the chat the talk is in, when that is not the one open here. */
  talkElsewhere?: string | null;
  /** The window's one list of promises, for list answers; null until listed. */
  promises: ShownPromises | null;
  promisesUnread: boolean;
  onStatus: (id: string, status: ItemStatus) => void;
  onOpenMeeting: (meetingId: string, utteranceId?: string) => void;
  /** Writes the note of a chat's talk and opens it; false when it can't be written now. */
  onWriteNote: (chatId: string) => Promise<boolean>;
  /** No AI model is set up: the box gives way to the way to set one up. */
  onSetUp?: () => void;
  /** The owner's own Ollama is installed and used: the page starts it when it isn't running. */
  ollamaApp?: boolean;
  /** Whether Web answers is on; undefined until settings load, when no hint shows either way. */
  webAnswers?: boolean;
  now?: () => number;
}

/** New chat and Chats at the head's top right, while the list is a panel; folded to their icons on
 *  a narrow head, their words kept as their names. */
const HEAD_BUTTON =
  "fold-button inline-flex min-h-8 items-center gap-1.5 rounded-lg bg-band px-3 py-1.5 text-[13px] leading-5 font-semibold whitespace-nowrap transition-colors hover:bg-band-deep";
const LINK = "ml-0.5 rounded-sm font-semibold text-ink underline decoration-rule underline-offset-[3px] hover:decoration-2";
const QUIET_LINK = "rounded-sm underline decoration-transparent underline-offset-[3px] hover:text-ink hover:decoration-rule";

// The Assistant: asking about the meetings, or anything, in chats that are kept. The page comes in
// as a meeting does: the head, then the thread on the note sheet, then the box at its foot, within
// the measure, with the Chats list beside them (a column from 68rem of page) or over them. While
// the owner talks, a strip stands in the box's place; leaving the chat ends the talk.
export function AssistantView({
  assistant,
  talk,
  talkElsewhere = null,
  promises,
  promisesUnread,
  onStatus,
  onOpenMeeting,
  onWriteNote,
  onSetUp,
  ollamaApp = false,
  webAnswers,
  now = Date.now,
}: AssistantViewProps) {
  const { open, prepare, typed } = assistant;
  const chat = open?.chat ?? null;
  const chatId = chat?.id ?? null;
  const messages = useMemo(() => [...(open?.messages ?? []), ...typed], [open?.messages, typed]);
  const writing = messages.find((m) => m.role === "assistant" && !isFinal(m)) ?? null;
  const held = chatId !== null && assistant.removing.includes(chatId);

  // Each chat's own: the switch moved but not yet carried by a question, Don't save, the refusal.
  const [shown, setShown] = useState(chatId);
  const [picked, setPicked] = useState<ChatMode | null>(null);
  const [dontSave, setDontSave] = useState(false);
  const [refused, setRefused] = useState<AssistantRefused | null>(null);
  // Talk pressed in a chat, and why it didn't start
  const [noTalk, setNoTalk] = useState<{ chatId: string | null; reply: TalkReply } | null>(null);
  if (shown !== chatId) {
    setShown(chatId);
    setPicked(null);
    setDontSave(false);
    setRefused(null);
  }
  const mode = picked ?? chat?.mode ?? "meetings";
  const elsewhere = talk.state !== null && talkElsewhere !== null;
  const talking = talk.state !== null && !elsewhere;
  const talkRefused = noTalk && noTalk.chatId === chatId ? noTalk.reply : null;
  const needsVoice = !talking && talkRefused?.reason === "no_voice";
  const over = talk.over && talk.over.chat_id === chatId ? talk.over : null;
  const talkEnded = over && strings.talkEnded[over.ended || "owner"];
  // The note of what was talked about: of a chat that is kept, once the talk is over.
  const noteable = !onSetUp && !talk.state && !talk.closing && !held && chat?.saved === true && messages.some((m) => m.role === "user" && m.spoken);
  const [noNote, setNoNote] = useState<string | null>(null); // the chat whose note was refused
  const writeNote = async () => {
    setNoNote(null);
    if (chatId && !(await onWriteNote(chatId))) setNoNote(chatId);
  };

  const [panel, setPanel] = useState(false);
  const chatsButton = useRef<HTMLButtonElement>(null);
  const field = useRef<HTMLTextAreaElement>(null); // the box's, or the strip's in its place
  const talkButton = useRef<HTMLButtonElement>(null);
  // Each New chat counts once: the render it causes (even on a chat that is already new) moves the
  // focus to the box, which shows by then, and no later render moves it again.
  const [toField, setToField] = useState(0);

  // The owner's Ollama starts as the page opens, when it isn't running and Evra can start it.
  const ollama = useOwnerOllama(ollamaApp && !onSetUp);
  const ollamaStarting = ollama?.state === "starting";
  // The model warms for the mode as the page opens and as the switch moves, once Ollama answers.
  useEffect(() => {
    if (!onSetUp && !ollamaStarting) prepare(mode); // no model: nothing to warm
  }, [prepare, mode, onSetUp, ollamaStarting]);
  useEffect(() => {
    if (toField > 0) field.current?.focus();
  }, [toField]);
  // One slot serves every question, so a busy refusal is stale once any reply ends.
  useEffect(
    () =>
      onEvent("chats.changed", () => {
        setRefused((r) => (r?.reason === "busy" ? null : r));
        setNoTalk((r) => (r?.reply.reason === "busy" ? null : r));
      }),
    [],
  );
  // What stands at the foot changes: the focus goes to the strip's field as a talk opens. What it
  // stood on having gone, it goes back to the box; the owner working elsewhere is left there.
  const foot = talking ? "strip" : needsVoice ? "voice" : "box";
  const stood = useRef<typeof foot>("box");
  const voiceCame = useRef(false);
  useLayoutEffect(() => {
    const was = stood.current;
    stood.current = foot;
    if (was === foot) return;
    if (foot === "strip") field.current?.focus();
    else if (foot === "box" && document.activeElement === document.body) {
      (voiceCame.current ? talkButton : field).current?.focus();
    }
    voiceCame.current = false;
  }, [foot]);

  // A question taken: the chat's mode is the one it carried. Refused: why, under the box.
  async function settle(asked: Promise<AssistantRefused | null>): Promise<boolean> {
    setRefused(null);
    setNoTalk(null);
    talk.forget();
    const refusal = await asked;
    setRefused(refusal);
    if (refusal === null) setPicked(null);
    return refusal === null;
  }
  const ask = (text: string, asking: Asking) => settle(assistant.ask(text, { ...asking, save: !dontSave }));

  async function startTalk() {
    setRefused(null);
    setNoTalk(null);
    const reply = await talk.start(chatId, !dontSave, picked);
    if (!reply) return;
    // words typed while it opened may have made a chat of their own
    if (reply.reason === "ended" || reply.reason === "recording") void assistant.refreshChats();
    if (reply.reason !== "ended") setNoTalk({ chatId, reply });
  }

  /** A turn typed in a talk: in the thread at once, and back in the field if it isn't taken. */
  async function say(text: string, setDraft: SetDraft): Promise<boolean> {
    const takeBack = assistant.type(text);
    setDraft("");
    if (await talk.say(text)) return true;
    takeBack();
    setDraft((since) => (since ? `${text}\n${since}` : text));
    return false;
  }

  function closePanel() {
    if (!panel) return;
    setPanel(false);
    chatsButton.current?.focus();
  }

  function newChat() {
    talk.leave();
    setPanel(false);
    setToField((n) => n + 1);
    void assistant.openChat(null); // sets the chat at once, in the same render as the count
  }

  const answers: AnswerActions = {
    // an answer's own asks (Ask in General, choices, Regenerate) wait while one is written, and
    // with no AI model set up: they would only fail
    writing: writing !== null || talking || onSetUp !== undefined,
    talking,
    promises,
    promisesUnread,
    onStatus,
    onOpenMeeting,
    onOpenChat: (id) => void assistant.openChat(id),
    onAsk: (text, askMode) => {
      setPicked(askMode); // Ask in General (or My meetings) moves the switch
      void ask(text, { mode: askMode });
    },
    onChoose: (messageId, what, index, label) => void settle(assistant.choose(messageId, what, index, label)),
    onRegenerate: (messageId, steer) => void settle(assistant.regenerate(messageId, steer)),
    ollama,
    now,
  };

  return (
    <div className="assistant enter relative flex h-full">
      <div className="measure-pad flex min-w-0 flex-1 flex-col">
        <ChatHead
          chat={chat}
          held={held}
          meter={open?.meter ?? null}
          now={now}
          note={noteable ? { id: open?.note_id ?? null, onOpen: onOpenMeeting, onWrite: () => void writeNote() } : null}
          onRename={(title) => (chatId ? assistant.rename(chatId, title) : Promise.resolve(false))}
          onRemove={() => {
            if (!chatId) return;
            talk.leave();
            assistant.remove(chatId);
          }}
          onUndo={() => chatId && assistant.undoRemove(chatId)}
          onContinue={() => {
            if (!chatId) return;
            talk.leave();
            void assistant.continueChat(chatId);
          }}
        >
          <div className="head-actions flex-none gap-2 pt-[0.15em]">
            <button type="button" onClick={newChat} className={HEAD_BUTTON}>
              <PlusIcon />
              <span className="fold-label">{strings.newChat}</span>
            </button>
            <button
              ref={chatsButton}
              type="button"
              aria-expanded={panel}
              onClick={() => setPanel((shown) => !shown)}
              className={cn(HEAD_BUTTON, panel && "bg-band-deep")}
            >
              <ChatIcon />
              <span className="fold-label">{strings.chats}</span>
            </button>
          </div>
        </ChatHead>
        <AssistantThread
          messages={messages}
          chatId={chatId}
          answers={answers}
          talkSays={
            talk.state
              ? `${elsewhere ? `${strings.talkStill(talkElsewhere)}. ` : ""}${talkStateText(talk.state, talk.ending)}`
              : talk.closing
                ? strings.talkMicClosing
                : needsVoice
                  ? strings.talkNeedsVoice
                  : talkEnded
          }
          onJumped={() => field.current?.focus()}
          empty={
            onSetUp || talking ? null : (
              <>
                {mode === "general" && webAnswers === false && <p className="measure pb-3 text-[13px] leading-5 text-muted">{strings.webAnswersOffHint}</p>}
                <StarterButtons mode={mode} starters={assistant.starters} onAsk={(text, asking) => void ask(text, asking)} />
              </>
            )
          }
        />
        {noNote !== null && noNote === chatId && (
          <p role="alert" className="shrink-0 px-[var(--gutter)] pt-2 text-[13px] leading-5 text-muted">
            {strings.talkNoteRefused}
          </p>
        )}
        {ollamaStarting && (
          <p role="status" className="shrink-0 px-[var(--gutter)] pt-2 text-[13px] leading-5 text-muted">
            {strings.startingOllama}
          </p>
        )}
        {talk.state && elsewhere && <TalkElsewhere talk={talk} state={talk.state} title={talkElsewhere} next={() => field.current} />}
        {talk.closing && <p className="shrink-0 px-[var(--gutter)] pt-2 text-[13px] leading-5 text-muted">{strings.talkMicClosing}</p>}
        {talkRefused?.reason === "mic" && !talking && (
          <div className="shrink-0 px-[var(--gutter)] pt-3">
            <Banner message={talkRefused.error ?? ""} hint={talkRefused.hint} onDismiss={() => setNoTalk(null)} />
          </div>
        )}
        {/* A talk's strip shows for as long as its microphone may be on, whatever else is so. A chat
            being deleted: the box steps aside. With no AI model set up, the way to set one up
            stands in its place: a question would only fail. */}
        <Drafted>
          {(draft, setDraft) =>
            talk.state && !elsewhere ? (
              <TalkStrip
                talk={talk}
                state={talk.state}
                field={field}
                draft={draft}
                onDraft={setDraft}
                onSay={(text) => say(text, setDraft)}
                onMode={(next) => {
                  setPicked(next); // the box keeps it after the talk
                  talk.setMode(next);
                }}
              />
            ) : held ? null : onSetUp ? (
              <NoModel text={strings.assistantNoModel} onSetUp={onSetUp} className="shrink-0 px-[var(--gutter)] pt-3 pb-6" />
            ) : needsVoice ? (
              <TalkNeedsVoice
                onReady={() => {
                  voiceCame.current = true;
                  setNoTalk(null);
                }}
                onNotNow={() => setNoTalk(null)}
              />
            ) : (
              <AssistantBox
                field={field}
                draft={draft}
                onDraft={setDraft}
                mode={mode}
                onMode={setPicked}
                writing={writing !== null}
                fresh={open === null}
                dontSave={dontSave}
                onDontSave={setDontSave}
                refusal={
                  refused
                    ? assistantRefusalText(refused.reason, refused.busyChat)
                    : talkRefused && talkRefused.reason !== "mic"
                      ? talkRefusalText(talkRefused.reason, talkRefused.busy_chat)
                      : null
                }
                onTalk={() => void startTalk()}
                talkButton={talkButton}
                talkStarting={talk.starting}
                talkWaiting={talk.waiting}
                talkElsewhere={elsewhere}
                talkEnded={
                  over && (
                    <>
                      <span>{talkEnded}</span> {formatDuration(over.seconds * 1000)}
                      {noteable && (
                        <>
                          {" · "}
                          <button type="button" onClick={() => void writeNote()} className={LINK}>
                            {open?.note_id ? strings.updateTalkNote : strings.writeTalkNote}
                          </button>
                        </>
                      )}
                    </>
                  )
                }
                slow={writing?.cpu === true}
                onSend={(text) => ask(text, { mode })}
                onStop={() => writing && assistant.stop(writing.id)}
              />
            )
          }
        </Drafted>
      </div>
      <ChatList
        chats={assistant.chats}
        openId={chatId}
        removing={assistant.removing}
        panel={panel}
        onOpen={(id) => {
          closePanel();
          if (id === chatId) return; // it is kept current already
          if (id !== talk.state?.chat_id) talk.leave(); // else back to a talk that still runs
          void assistant.openChat(id);
        }}
        onNew={newChat}
        onUndo={assistant.undoRemove}
        onClose={closePanel}
        now={now}
      />
    </div>
  );
}

type SetDraft = (draft: string | ((since: string) => string)) => void;

/** What is typed and not sent, kept whichever of the box and the strip stands at the foot. It is
 *  held here and not by the page, so a letter typed doesn't draw the whole thread again. */
function Drafted({ children }: { children: (draft: string, setDraft: SetDraft) => ReactNode }) {
  const [draft, setDraft] = useState("");
  return children(draft, setDraft);
}

interface ChatHeadProps {
  /** Null for a new chat. */
  chat: ChatSummary | null;
  /** Being deleted, for its five seconds. */
  held: boolean;
  /** The summary's share of its room, once that nears full. */
  meter: number | null;
  /** The note of its talk, to write, or to open (its meeting's id) and write again. */
  note: { id: string | null; onOpen: (meetingId: string) => void; onWrite: () => void } | null;
  now: () => number;
  onRename: (title: string) => Promise<boolean>;
  onRemove: () => void;
  onUndo: () => void;
  onContinue: () => void;
  /** New chat and Chats, while the list is a panel. */
  children: ReactNode;
}

// The chat's title, renamed in place as a meeting's is; under it when it was last used, Not saved
// for a chat kept in memory only, and Delete chat, which holds it five seconds with Undo. A new
// chat is "New chat", with no pencil and no line. When the chat is long, the meter.
function ChatHead({ chat, held, meter, note, now, onRename, onRemove, onUndo, onContinue, children }: ChatHeadProps) {
  const remove = useRef<HTMLButtonElement>(null);
  const undo = useRef<HTMLButtonElement>(null);
  const pressed = useRef(false); // Delete or Undo was pressed: the other takes the focus
  useLayoutEffect(() => {
    if (!pressed.current) return;
    pressed.current = false;
    (held ? undo : remove).current?.focus();
  }, [held]);
  return (
    <header className="assistant-head shrink-0 px-[var(--gutter)] pt-[30px]">
      <div className="flex items-start justify-between gap-x-8 gap-y-4">
        <div className="min-w-0 flex-[1_1_20rem]">
          {chat ? (
            <ChatTitle key={chat.id} title={chat.title} held={held} onRename={onRename} />
          ) : (
            <h1 className={DISPLAY_TITLE}>{strings.newChat}</h1>
          )}
          {chat && (
            <p className="mt-2 text-[13px] leading-5 text-muted tabular-nums">
              {held ? (
                <>
                  <span className="font-semibold text-ink">{strings.deleted}</span>
                  {" · "}
                  <button
                    ref={undo}
                    type="button"
                    onClick={() => {
                      pressed.current = true;
                      onUndo();
                    }}
                    className={LINK}
                  >
                    {strings.undo}
                  </button>
                </>
              ) : (
                <>
                  {chatTime(chat.updated_at, now())}
                  {chat.saved ? null : ` · ${strings.notSaved}`}
                  {" · "}
                  {note?.id && (
                    <>
                      <button type="button" onClick={() => note.id && note.onOpen(note.id)} className={QUIET_LINK}>
                        {strings.openTalkNote}
                      </button>
                      {" · "}
                    </>
                  )}
                  {note && (
                    <>
                      <button type="button" onClick={note.onWrite} className={QUIET_LINK}>
                        {note.id ? strings.updateTalkNote : strings.writeTalkNote}
                      </button>
                      {" · "}
                    </>
                  )}
                  <button
                    ref={remove}
                    type="button"
                    onClick={() => {
                      pressed.current = true;
                      onRemove();
                    }}
                    className={QUIET_LINK}
                  >
                    {strings.deleteChat}
                  </button>
                </>
              )}
            </p>
          )}
        </div>
        {children}
      </div>
      {meter !== null && (
        // the summary's share, level with the sentence's first line, then the sentence and its offer
        <div className="mt-1.5 flex items-start gap-2.5 text-[13px] leading-5 text-muted">
          <span aria-hidden="true" className="mt-2 h-1 w-16 flex-none overflow-hidden rounded-full bg-band-deep">
            <span data-meter-fill className="block h-full bg-rule" style={{ width: `${Math.round(meter * 100)}%` }} />
          </span>
          <p>
            {strings.meterText}{" "}
            <button type="button" onClick={onContinue} className={LINK}>
              {strings.continueChat}
            </button>
          </p>
        </div>
      )}
    </header>
  );
}

// Renamed as a meeting's title is: the pencil opens an input in the display type on the band;
// Enter saves and Escape cancels, either putting the focus back on the pencil. An empty title asks
// for one; a save that fails says so, the input kept open.
function ChatTitle({ title, held, onRename }: { title: string; held: boolean; onRename: (title: string) => Promise<boolean> }) {
  const { editing, refusal, refusalId, opener, input } = useInlineEdit<"refused">({
    initial: title,
    save: async (value) => ((await onRename(value)) ? null : "refused"),
    refusalText: () => null,
  });
  if (!editing) {
    return (
      <div className="flex items-start gap-2">
        <h1 className={cn(DISPLAY_TITLE, held && "text-muted")}>{title}</h1>
        {!held && (
          <button type="button" aria-label={strings.renameChat} {...opener} className={RENAME_PENCIL}>
            <PencilIcon />
          </button>
        )}
      </div>
    );
  }
  return (
    <>
      <input aria-label={strings.chatTitle} maxLength={200} {...input} className={TITLE_INPUT} />
      <InlineRefusal refusal={refusal} id={refusalId} />
    </>
  );
}
