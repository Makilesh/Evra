import { useId, useLayoutEffect, useRef, useState, type FocusEvent, type ReactNode, type RefObject } from "react";
import { getApi, type ItemStatus, type OpenPromise } from "@/bridge";
import { DoneBox } from "@/components/PointRow";
import { chatTime, dayLabel, dueOf, formatClock } from "@/format";
import { cn } from "@/lib/utils";
import { strings } from "@/strings";
import type { Direction, ShownPromises } from "@/usePeople";

interface PromiseSectionsProps {
  promises: ShownPromises;
  onStatus: (id: string, status: ItemStatus) => void;
  /** Open a promise's meeting; at the transcript line it cites, when given. */
  onOpenMeeting: (meetingId: string, utteranceId?: string) => void;
  /** Open the chat a task was said in. */
  onOpenChat?: (chatId: string) => void;
  /** The tasks of the reminder just clicked: each offers to be reminded of again. */
  reminded?: string[];
  /** Where the focus goes when a row leaves with it and no row is left to take it. */
  fallback: RefObject<HTMLElement | null>;
  /** 2: the Promises page's sections; 3: groups in an Assistant list answer, under its question. */
  level?: 2 | 3;
  className?: string;
  now?: () => number;
}

const SECTIONS: { direction: Direction; title: string }[] = [
  { direction: "you", title: strings.youPromised },
  { direction: "them", title: strings.theyPromised },
];

/** Where the focus is among the rows: the control, and its row. */
interface Focused {
  control: Element;
  id: string;
  direction: Direction;
}

// What you promised, then what they did, as note rows on the sheet: the Promises page and the
// Assistant's list answers both show them. A section with no rows is left out. Keep it rendered
// while the rows come and go, even with none left: it hands the focus on when a row leaves with it.
export function PromiseSections({
  promises,
  onStatus,
  onOpenMeeting,
  onOpenChat,
  reminded,
  fallback,
  level = 2,
  className,
  now = Date.now,
}: PromiseSectionsProps) {
  const ids = useId();
  const sheet = useRef<HTMLDivElement>(null);
  const focused = useRef<Focused | null>(null);
  const before = useRef<ShownPromises | null>(null); // the rows as the last render showed them

  /** The control and its row; null outside the rows. */
  function locate(control: Element): Focused | null {
    const row = control.closest<HTMLElement>("[data-promise-id]");
    const id = row?.dataset.promiseId;
    const direction = row?.closest<HTMLElement>("[data-direction]")?.dataset.direction as Direction | undefined;
    return id && direction ? { control, id, direction } : null;
  }

  // A control that goes with the focus in it hands the focus to the Done box now in its row's
  // place: its own row's when the row stays (a refused set-aside's Undo goes), else the row that
  // came after it, else the one before, else the fallback. The neighbours are the rows as last
  // shown, so rows that left above it meanwhile don't move the target. The keyboard keeps its place.
  useLayoutEffect(() => {
    const shown = before.current;
    before.current = promises;
    const last = focused.current;
    if (!last || last.control.isConnected) return;
    const active = document.activeElement;
    if (active && active !== document.body) {
      focused.current = sheet.current?.contains(active) ? locate(active) : null; // it went elsewhere
      return;
    }
    focused.current = null;
    const present = new Set(promises[last.direction].map((r) => r.promise.id));
    const then = shown?.[last.direction].map((r) => r.promise.id) ?? [];
    const at = Math.max(0, then.indexOf(last.id));
    const next = [...then.slice(at), ...then.slice(0, at).reverse()].find((id) => present.has(id));
    const rows = Array.from(sheet.current?.querySelectorAll<HTMLElement>("[data-promise-id]") ?? []);
    const box = rows.find((row) => row.dataset.promiseId === next)?.querySelector<HTMLElement>('input[type="checkbox"]');
    (box ?? fallback.current)?.focus();
  });

  function track(event: FocusEvent<HTMLDivElement>) {
    focused.current = locate(event.target);
  }

  // The focus left the rows (Tab, a click elsewhere): forget it. A control that leaves with its
  // row is gone from the page by then, and the effect above has moved the focus already.
  function untrack(event: FocusEvent<HTMLDivElement>) {
    const control = event.target;
    queueMicrotask(() => {
      const away = !sheet.current?.contains(document.activeElement);
      if (focused.current?.control === control && control.isConnected && away) focused.current = null;
    });
  }

  const Head = level === 2 ? SectionHead : GroupHead;
  return (
    <div ref={sheet} onFocus={track} onBlur={untrack} className={className}>
      {SECTIONS.filter(({ direction }) => promises[direction].length > 0).map(({ direction, title }) => (
        <section key={direction} aria-labelledby={`${ids}-${direction}`} data-direction={direction}>
          <Head id={`${ids}-${direction}`}>{title}</Head>
          <ul>
            {promises[direction].map((row) => (
              <PromiseRow
                key={row.promise.id}
                promise={row.promise}
                status={row.status}
                onStatus={onStatus}
                onOpenMeeting={onOpenMeeting}
                onOpenChat={onOpenChat}
                reminded={reminded?.includes(row.promise.id)}
                now={now}
              />
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

/** A section's head on the sheet: caps in rule green, with a detent on the rule. */
export function SectionHead({ id, children }: { id: string; children: ReactNode }) {
  return (
    <div className="sheet-row">
      <h2 id={id} className="sheet-point caps pt-[18px] pb-1 text-[15px] leading-[18px] text-rule">
        {children}
      </h2>
      <span className="sheet-mid on-rule pt-[22px]">
        <span className="detent" />
      </span>
    </div>
  );
}

/** A group within an answer, named in small muted caps on the rule, with no detent (as "You
 *  promised" in an Assistant list answer, under its question). */
export function GroupHead({ id, children }: { id: string; children: ReactNode }) {
  return (
    <div className="sheet-row">
      <h3 id={id} className="sheet-point caps pt-3 pb-0.5 text-[13px] leading-4 text-muted">
        {children}
      </h3>
      <span className="sheet-mid on-rule" />
    </div>
  );
}

interface PromiseRowProps {
  promise: OpenPromise;
  /** As the window shows it: done or set aside, the row says so and offers Undo. */
  status: ItemStatus;
  onStatus: (id: string, status: ItemStatus) => void;
  onOpenMeeting: (meetingId: string, utteranceId?: string) => void;
  /** Open the chat a task was said in. */
  onOpenChat?: (chatId: string) => void;
  reminded?: boolean;
  now?: () => number;
}

/** One promise on the sheet: its Done box, the task and when it is due | the time tab of the line
 *  it came from, on the rule | who, which meeting and when, opening that meeting. Ticked, it says
 *  Done with Undo; "Not a promise" sets it aside, with Undo too. */
export function PromiseRow({ promise, status, onStatus, onOpenMeeting, onOpenChat, reminded = false, now = Date.now }: PromiseRowProps) {
  const box = useRef<HTMLInputElement>(null);
  const undo = useRef<HTMLButtonElement>(null);
  const toUndo = useRef(false); // "Not a promise" was pressed: its Undo takes the focus
  useLayoutEffect(() => {
    if (toUndo.current && status === "dismissed") undo.current?.focus();
    toUndo.current = false;
  }, [status]);
  const done = status === "done";
  const aside = status === "dismissed";
  const remindAt = promise.remind_at ?? null;
  const facts = [dueOf(promise), remindAt !== null && strings.reminderAt(chatTime(remindAt, now()))].filter(Boolean);
  return (
    <li data-promise-id={promise.id} className="group/row sheet-row point-row">
      <div className="sheet-point flex items-start gap-2.5">
        <DoneBox
          ref={box}
          checked={done}
          label={strings.markDone(promise.text)}
          onChange={(checked) => onStatus(promise.id, checked ? "done" : "open")}
        />
        <div className="min-w-0">
          {/* set aside, it goes muted, but is not struck through: it wasn't done */}
          <p className={cn((done || aside) && "text-muted", done && "line-through")}>{promise.text}</p>
          <p className="text-[13px] leading-5 text-muted tabular-nums">
            {done || aside ? (
              <>
                <span className={cn("font-semibold", done && "text-rule-ink")}>
                  {done ? strings.done : strings.setAside}
                </span>
                {" · "}
                <button
                  ref={undo}
                  type="button"
                  onClick={() => {
                    box.current?.focus(); // the keyboard stays on the row, whose Undo goes
                    onStatus(promise.id, "open");
                  }}
                  className="ml-0.5 rounded-sm font-semibold text-ink underline decoration-rule underline-offset-[3px] hover:decoration-2"
                >
                  {strings.undo}
                </button>
              </>
            ) : (
              <>
                {facts.map((fact) => `${fact} · `).join("")}
                <button
                  key="aside" // never Undo's own button again: the focus would stay on it
                  type="button"
                  onClick={() => {
                    toUndo.current = true;
                    onStatus(promise.id, "dismissed");
                  }}
                  className={cn(
                    "rounded-sm underline decoration-transparent underline-offset-[3px] hover:text-ink hover:decoration-rule",
                    facts.length > 0 && "ml-0.5", // after "due · ", the focus ring clears the dot
                  )}
                >
                  {strings.notAPromise}
                </button>
              </>
            )}
          </p>
          {reminded && status === "open" && remindAt === null && <RemindAgain id={promise.id} />}
        </div>
      </div>
      <PromisePlace promise={promise} onOpenMeeting={onOpenMeeting} onOpenChat={onOpenChat} now={now} />
    </li>
  );
}

const intoView = (line: HTMLElement | null) => line?.scrollIntoView({ block: "nearest" });

/** "Remind me again in an hour · tomorrow", in words that Python reads as the owner's own. */
function RemindAgain({ id }: { id: string }) {
  const [failed, setFailed] = useState(false);
  const again = (words: string) => () =>
    void getApi()
      .then((api) => api.remind_of_task(id, words))
      .then((reply) => setFailed(!reply.ok), () => setFailed(true));
  const button = (words: string) => (
    <button type="button" onClick={again(words)} className="rounded-sm font-semibold text-ink underline decoration-rule underline-offset-[3px] hover:decoration-2">
      {words}
    </button>
  );
  return (
    <p ref={intoView} className="text-[13px] leading-5 text-muted">
      {strings.remindAgain} {button(strings.inAnHour)} · {button(strings.tomorrowMorning)}
      {failed && <span role="status"> · {strings.taskNotChanged}</span>}
    </p>
  );
}

/** Where a promise came from, after its point cell: the time tab of the line it cites on the rule
 *  (it opens the transcript there), and who, which meeting and when on the far side (it opens the
 *  meeting on its note), or its chat for a task said in one. */
export function PromisePlace({
  promise,
  onOpenMeeting,
  onOpenChat,
  now,
}: {
  promise: OpenPromise;
  onOpenMeeting: (meetingId: string, utteranceId?: string) => void;
  /** Open the chat a task was said in. */
  onOpenChat?: (chatId: string) => void;
  now: () => number;
}) {
  const { meeting_id: meeting, chat_id: chat, utterance_id: line } = promise;
  const who = promise.person?.name ?? promise.who ?? (meeting !== null && strings.them);
  const where = [who, promise.meeting_title, dayLabel(promise.started_at, now())].filter(Boolean).join(" · ");
  return (
    <>
      <span className="sheet-mid on-rule">
        {meeting !== null && line !== null && promise.start_ms !== null && (
          <button
            type="button"
            onClick={() => onOpenMeeting(meeting, line)}
            aria-label={strings.jumpTo(formatClock(promise.start_ms))}
            className="time-tab"
          >
            {formatClock(promise.start_ms)}
          </button>
        )}
      </span>
      <div className="sheet-quotes">
        {meeting !== null ? (
          <MeetingLink label={where} onOpen={() => onOpenMeeting(meeting)} />
        ) : chat && onOpenChat ? (
          <MeetingLink label={where} onOpen={() => onOpenChat(chat)} />
        ) : (
          <span className="text-[13px] leading-5 text-muted">{where}</span>
        )}
      </div>
    </>
  );
}

/** A row's 13px link to a meeting on the sheet's far side: muted with a faint rule underline, ink
 *  while its row is hovered or holds the focus. `expanded` makes it a toggle. */
export function MeetingLink({ label, onOpen, expanded }: { label: string; onOpen: () => void; expanded?: boolean }) {
  return (
    <button
      type="button"
      aria-expanded={expanded}
      onClick={onOpen}
      className="rounded-sm text-left text-[13px] leading-5 text-muted underline decoration-rule/50 underline-offset-[3px] group-focus-within/row:text-ink group-hover/row:text-ink hover:decoration-rule hover:decoration-2"
    >
      {label}
    </button>
  );
}
