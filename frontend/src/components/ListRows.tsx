import { useRef, type ReactNode } from "react";
import type { AnswerList, MeetingSummary, RecordRow } from "@/bridge";
import type { AnswerActions } from "@/components/AnswerRows";
import { MeetingLink, PromiseSections } from "@/components/PromiseSections";
import { dayLabel, formatClock, meetingLine } from "@/format";
import { cn } from "@/lib/utils";
import { strings } from "@/strings";
import type { ShownPromise } from "@/usePeople";

// A list answer's rows on the note sheet (promises, meetings, decisions and open questions), and
// the small rows every answer is built from: a line on the rule, a time tab, a meeting.

export const META = "text-[13px] leading-5 text-muted tabular-nums";

/** A row of the sheet with only its point cell, on the rule. */
export function Line({ className, children }: { className?: string; children: ReactNode }) {
  return (
    <div className="sheet-row">
      <div className={cn("sheet-point", className)}>{children}</div>
      <span className="sheet-mid on-rule" />
    </div>
  );
}

export function TimeTab({ ms, onOpen }: { ms: number; onOpen: () => void }) {
  return (
    <button type="button" onClick={onOpen} aria-label={strings.jumpTo(formatClock(ms))} className="time-tab">
      {formatClock(ms)}
    </button>
  );
}

/** A meeting as one button: its title, and its date line on the far side. */
export function MeetingRow({ title, line, onOpen, disabled = false }: { title: string; line: string; onOpen: () => void; disabled?: boolean }) {
  return (
    <li>
      <button
        type="button"
        onClick={onOpen}
        disabled={disabled}
        className="sheet-row point-row w-full text-left disabled:cursor-not-allowed disabled:text-muted"
      >
        <span className="sheet-point font-semibold">{title}</span>
        <span className="sheet-mid on-rule" />
        <span className={cn("sheet-quotes", META)}>{line}</span>
      </button>
    </li>
  );
}

/** One list's rows, by what it lists. */
export function ListRows({ list, actions }: { list: AnswerList; actions: AnswerActions }) {
  const { onOpenMeeting, now } = actions;
  if (list.what === "promises") return <PromiseRows ids={list.rows as string[]} count={list.count} actions={actions} />;
  if (list.what === "meetings") {
    return (
      <ul>
        {(list.rows as MeetingSummary[]).map((meeting) => (
          <MeetingRow key={meeting.id} title={meeting.title} line={meetingLine(meeting, now())} onOpen={() => onOpenMeeting(meeting.id)} />
        ))}
      </ul>
    );
  }
  return (
    <ul>
      {(list.rows as RecordRow[]).map((row) => (
        <RecordItem key={row.id} row={row} onOpenMeeting={onOpenMeeting} now={now} />
      ))}
    </ul>
  );
}

/** A promise list: the Promises page's rows from the window's one list, filtered to the answer's
 *  ids in their order, so a tick goes through the one queue. Rows done or set aside since have
 *  left the list, and are counted under it. */
function PromiseRows({ ids, count, actions }: { ids: string[]; count: number; actions: AnswerActions }) {
  const rows = useRef<HTMLDivElement>(null); // takes the focus when the last row leaves with it
  const { promises } = actions;
  if (promises === null) return actions.promisesUnread ? <Line className={cn(META, "pt-2")}>{strings.promisesUnread}</Line> : null;
  const place = new Map(ids.map((id, n) => [id, n]));
  const ours = (listed: ShownPromise[]) =>
    listed.filter((row) => place.has(row.promise.id)).sort((a, b) => (place.get(a.promise.id) ?? 0) - (place.get(b.promise.id) ?? 0));
  const shown = { you: ours(promises.you), them: ours(promises.them) };
  const gone = count - shown.you.length - shown.them.length;
  return (
    <div ref={rows} tabIndex={-1} className="outline-none">
      <PromiseSections
        promises={shown}
        level={3}
        onStatus={actions.onStatus}
        onOpenMeeting={actions.onOpenMeeting}
        onOpenChat={actions.onOpenChat}
        fallback={rows}
        now={actions.now}
      />
      {gone > 0 && <Line className={cn(META, "pt-2.5 pb-0.5")}>{strings.doneSince(gone)}</Line>}
    </div>
  );
}

/** A decision or an open question: the point | the time tab of its line, which opens the
 *  transcript there | its meeting, with who it was with when it names someone. */
function RecordItem({ row, onOpenMeeting, now }: { row: RecordRow; onOpenMeeting: AnswerActions["onOpenMeeting"]; now: () => number }) {
  const where = [row.person?.name, row.meeting_title, dayLabel(row.started_at, now())].filter(Boolean).join(" · ");
  const line = row.utterance_id;
  return (
    <li className="group/row sheet-row point-row">
      <p className="sheet-point">{row.text}</p>
      <span className="sheet-mid on-rule">
        {line !== null && row.start_ms !== null && <TimeTab ms={row.start_ms} onOpen={() => onOpenMeeting(row.meeting_id, line)} />}
      </span>
      <div className="sheet-quotes">
        <MeetingLink label={where} onOpen={() => onOpenMeeting(row.meeting_id)} />
      </div>
    </li>
  );
}
