import { useEffect, useId, useRef } from "react";
import type { ChatSummary } from "@/bridge";
import { CloseIcon, PlusIcon } from "@/components/icons";
import { dayLabel, formatTime } from "@/format";
import { cn } from "@/lib/utils";
import { strings } from "@/strings";

interface ChatListProps {
  /** Null until Python has listed them. */
  chats: ChatSummary[] | null;
  openId: string | null;
  /** Chats being deleted, held five seconds for Undo. */
  removing: string[];
  /** Laid over the page (a page narrower than 68rem), with a close button. */
  panel: boolean;
  onOpen: (chatId: string) => void;
  onNew: () => void;
  onUndo: (chatId: string) => void;
  onClose: () => void;
  now?: () => number;
}

interface DayGroup {
  label: string;
  chats: ChatSummary[];
}

function byDay(chats: ChatSummary[], now: number): DayGroup[] {
  const groups = new Map<string, ChatSummary[]>();
  for (const chat of chats) {
    const label = dayLabel(chat.updated_at, now);
    groups.set(label, [...(groups.get(label) ?? []), chat]);
  }
  return [...groups].map(([label, listed]) => ({ label, chats: listed }));
}

// The chats, newest first, under the day they were last used, as the rail lists meetings. From
// 68rem of page a column at the page's right; narrower, a panel over it that the head's Chats
// opens: the focus goes to the open chat's row, and Escape, the close button or a chosen chat
// closes it (the page puts the focus back on Chats).
export function ChatList({ chats, openId, removing, panel, onOpen, onNew, onUndo, onClose, now = Date.now }: ChatListProps) {
  const head = useId();
  const list = useRef<HTMLElement>(null);

  useEffect(() => {
    if (!panel) return;
    const rows = list.current;
    (rows?.querySelector<HTMLElement>('[aria-current="true"]') ?? rows?.querySelector<HTMLElement>("[data-new-chat]"))?.focus();
  }, [panel]);

  return (
    <section
      ref={list}
      aria-labelledby={head}
      data-panel={panel ? "" : undefined}
      onKeyDown={(event) => {
        if (panel && event.key === "Escape") {
          event.preventDefault();
          onClose();
        }
      }}
      className="chats"
    >
      <div className="flex min-h-8 items-center gap-2">
        <h2 id={head} className="caps flex-1 text-[15px] leading-[18px] text-rule">
          {strings.chats}
        </h2>
        <button
          type="button"
          data-new-chat
          onClick={onNew}
          className="inline-flex min-h-8 items-center gap-1.5 rounded-lg bg-band px-3 py-1.5 text-[13px] leading-5 font-semibold whitespace-nowrap transition-colors hover:bg-band-deep"
        >
          <PlusIcon />
          {strings.newChat}
        </button>
        {panel && (
          <button
            type="button"
            aria-label={strings.closeChats}
            onClick={onClose}
            className="chats-close inline-flex size-8 shrink-0 items-center justify-center rounded-lg text-muted transition-colors hover:bg-band hover:text-ink"
          >
            <CloseIcon />
          </button>
        )}
      </div>
      {chats?.length === 0 && <p className="pt-4 text-muted">{strings.noChats}</p>}
      {chats && chats.length > 0 && (
        <div className="-mx-3 mt-1 min-h-0 flex-1 overflow-y-auto pb-7 [mask-image:linear-gradient(to_bottom,black_calc(100%-28px),transparent)]">
          {byDay(chats, now()).map((group) => (
            <section key={group.label} aria-label={group.label}>
              <h3 className="caps px-3 pt-3.5 pb-1.5 text-[14px] leading-4 text-muted">{group.label}</h3>
              <ul>
                {group.chats.map((chat) => (
                  <li key={chat.id}>
                    {removing.includes(chat.id) ? (
                      <Held chat={chat} onUndo={() => onUndo(chat.id)} />
                    ) : (
                      <ChatItem chat={chat} current={chat.id === openId} onOpen={() => onOpen(chat.id)} />
                    )}
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </section>
  );
}

/** A chat as one button: its title over the time it was last used, then General and Not saved; a
 *  chat whose answer is being written leads that line with a rule-green pip. */
function ChatItem({ chat, current, onOpen }: { chat: ChatSummary; current: boolean; onOpen: () => void }) {
  const meta = [formatTime(chat.updated_at), chat.mode === "general" && strings.general, !chat.saved && strings.notSaved]
    .filter(Boolean)
    .join(" · ");
  return (
    <button
      type="button"
      onClick={onOpen}
      aria-current={current ? "true" : undefined}
      className={cn("grid w-full rounded-lg px-3 py-[7px] text-left transition-colors", current ? "bg-band-deep" : "hover:bg-band")}
    >
      <span className="truncate font-semibold">{chat.title}</span>
      <span className="flex items-center gap-1.5 text-[13px] leading-[18px] text-muted tabular-nums">
        {chat.replying && (
          <>
            <span aria-hidden="true" className="size-2 flex-none rounded-full bg-rule" />
            <span className="sr-only">{strings.writing}</span>
          </>
        )}
        {meta}
      </span>
    </button>
  );
}

/** A chat being deleted: its title muted, and Deleted with Undo for its five seconds. */
function Held({ chat, onUndo }: { chat: ChatSummary; onUndo: () => void }) {
  return (
    <div className="grid rounded-lg px-3 py-[7px]">
      <span className="truncate font-semibold text-muted">{chat.title}</span>
      <span className="text-[13px] leading-[18px] text-muted">
        <span className="font-semibold text-ink">{strings.deleted}</span>
        {" · "}
        <button
          type="button"
          onClick={onUndo}
          className="ml-0.5 rounded-sm font-semibold text-ink underline decoration-rule underline-offset-[3px] hover:decoration-2"
        >
          {strings.undo}
        </button>
      </span>
    </div>
  );
}
