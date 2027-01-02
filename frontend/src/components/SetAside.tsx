import { useId, useLayoutEffect, useRef, useState, type FocusEvent, type RefObject } from "react";
import type { ItemStatus, OpenPromise } from "@/bridge";
import { PromisePlace } from "@/components/PromiseSections";
import { dueOf } from "@/format";
import { strings } from "@/strings";

interface SetAsideProps {
  /** The promises set aside as not ones, the most recently set aside first. */
  rows: OpenPromise[];
  onStatus: (id: string, status: ItemStatus) => void;
  /** Open a promise's meeting; at the transcript line it cites, when given. */
  onOpenMeeting: (meetingId: string, utteranceId?: string) => void;
  /** Open the chat a task was said in. */
  onOpenChat?: (chatId: string) => void;
  /** Where the focus goes when the last row leaves with it. */
  fallback: RefObject<HTMLElement | null>;
  now?: () => number;
}

/** Where the focus is among the rows: the control, and its row. */
interface Focused {
  control: Element;
  id: string;
}

// The promises set aside as not ones, at the foot of the Promises page's sheet: a section with its
// head and a Show/Hide toggle, collapsed each time the page opens, and left out with none set
// aside. Each row puts its promise back in its list. Keep it rendered while the rows come and go,
// even with none left: it hands the focus on when a row leaves with it.
export function SetAside({ rows, onStatus, onOpenMeeting, onOpenChat, fallback, now = Date.now }: SetAsideProps) {
  const ids = useId();
  const [open, setOpen] = useState(false);
  const section = useRef<HTMLElement>(null);
  const toggle = useRef<HTMLButtonElement>(null);
  const focused = useRef<Focused | null>(null);
  const before = useRef<string[]>([]); // the rows' ids as the last render showed them

  // A Put back that goes with its row hands the focus to the Put back now in its place: the row
  // that came after it, else the one before, else the toggle, else the fallback. The neighbours
  // are the rows as last shown, so rows that left meanwhile don't move the target.
  useLayoutEffect(() => {
    const shown = before.current;
    before.current = open ? rows.map((p) => p.id) : [];
    const last = focused.current;
    if (!last || last.control.isConnected) return;
    focused.current = null;
    const active = document.activeElement;
    if (active && active !== document.body) return; // it went elsewhere
    const present = new Set(before.current);
    const at = Math.max(0, shown.indexOf(last.id));
    const next = [...shown.slice(at + 1), ...shown.slice(0, at).reverse()].find((id) => present.has(id));
    const items = Array.from(section.current?.querySelectorAll<HTMLElement>("[data-set-aside-id]") ?? []);
    const button = items.find((item) => item.dataset.setAsideId === next)?.querySelector<HTMLElement>("[data-put-back]");
    (button ?? toggle.current ?? fallback.current)?.focus();
  });

  function track(event: FocusEvent<HTMLElement>) {
    const id = event.target.closest<HTMLElement>("[data-set-aside-id]")?.dataset.setAsideId;
    focused.current = id ? { control: event.target, id } : null;
  }

  // The focus left the rows (Tab, a click elsewhere): forget it. A control that leaves with its
  // row is gone from the page by then, and the effect above has moved the focus already.
  function untrack(event: FocusEvent<HTMLElement>) {
    const control = event.target;
    queueMicrotask(() => {
      const away = !section.current?.contains(document.activeElement);
      if (focused.current?.control === control && control.isConnected && away) focused.current = null;
    });
  }

  if (rows.length === 0) return null;
  const head = `${ids}-head`;
  const list = `${ids}-list`;
  return (
    <section ref={section} aria-labelledby={head} onFocus={track} onBlur={untrack}>
      <div className="sheet-row">
        <div className="sheet-point flex items-baseline gap-3 pt-[18px] pb-1">
          <h2 id={head} className="caps text-[15px] leading-[18px] text-rule">
            {strings.setAside}
          </h2>
          <button
            ref={toggle}
            type="button"
            aria-expanded={open}
            aria-controls={open ? list : undefined}
            aria-label={open ? strings.hideSetAsideLabel : strings.showSetAsideLabel(rows.length)}
            onClick={() => setOpen((shown) => !shown)}
            className="rounded-sm text-[13px] leading-5 text-muted underline decoration-transparent underline-offset-[3px] hover:text-ink hover:decoration-rule"
          >
            {open ? strings.hideSetAside : strings.showSetAside(rows.length)}
          </button>
        </div>
        <span className="sheet-mid on-rule pt-[22px]">
          <span className="detent" />
        </span>
      </div>
      {open && (
        <ul id={list}>
          {rows.map((promise) => (
            <SetAsideRow
              key={promise.id}
              promise={promise}
              onStatus={onStatus}
              onOpenMeeting={onOpenMeeting}
              onOpenChat={onOpenChat}
              now={now}
            />
          ))}
        </ul>
      )}
    </section>
  );
}

interface SetAsideRowProps {
  promise: OpenPromise;
  onStatus: (id: string, status: ItemStatus) => void;
  onOpenMeeting: (meetingId: string, utteranceId?: string) => void;
  /** Open the chat a task was said in. */
  onOpenChat?: (chatId: string) => void;
  now: () => number;
}

/** One promise set aside: the task in muted ink, not struck through (it wasn't done), where a
 *  promise row's task sits; under it the list it goes back to and Put back | the time tab of the
 *  line it came from, on the rule | who, which meeting and when. */
function SetAsideRow({ promise, onStatus, onOpenMeeting, onOpenChat, now }: SetAsideRowProps) {
  const due = dueOf(promise);
  return (
    <li data-set-aside-id={promise.id} className="group/row sheet-row point-row">
      <div className="sheet-point flex items-start gap-2.5">
        <span aria-hidden="true" className="w-4 flex-none" />
        <div className="min-w-0">
          <p className="text-muted">{promise.text}</p>
          <p className="text-[13px] leading-5 text-muted tabular-nums">
            {due && `${due} · `}
            {promise.owner === "You" ? strings.youPromised : strings.theyPromised}
            {" · "}
            <button
              type="button"
              data-put-back
              aria-label={strings.putBackLabel(promise.text)}
              // The row goes at once, and the next row's Put back takes its place, under the
              // pointer and with the focus: a double-click's second click, or a held Enter's
              // repeats, must not put that one back too. A click from the keyboard has detail 0.
              onClick={(event) => {
                if (event.detail <= 1) onStatus(promise.id, "open");
              }}
              onKeyDown={(event) => {
                if (event.repeat) event.preventDefault();
              }}
              className="ml-0.5 rounded-sm font-semibold text-ink underline decoration-rule underline-offset-[3px] hover:decoration-2"
            >
              {strings.putBack}
            </button>
          </p>
        </div>
      </div>
      <PromisePlace promise={promise} onOpenMeeting={onOpenMeeting} onOpenChat={onOpenChat} now={now} />
    </li>
  );
}
