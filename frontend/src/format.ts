// Times and dates as the window shows them (en dash between two dates: "16–22 Nov").
import type { MeetingSummary, OpenPromise } from "@/bridge";
import { strings } from "@/strings";

const DAY_MS = 86_400_000;

export function formatClock(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  const hours = Math.floor(total / 3600);
  const minutes = String(Math.floor((total % 3600) / 60)).padStart(2, "0");
  const seconds = String(total % 60).padStart(2, "0");
  return hours > 0 ? `${hours}:${minutes}:${seconds}` : `${minutes}:${seconds}`;
}

export function formatDuration(ms: number | null): string {
  if (ms === null) return "";
  const minutes = Math.round(ms / 60_000);
  return minutes < 1 ? "<1 min" : `${minutes} min`;
}

export function formatTime(epochMs: number): string {
  return new Date(epochMs).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
}

function formatDay(epochMs: number): string {
  return new Date(epochMs).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
}

function startOfDay(epochMs: number): number {
  const day = new Date(epochMs);
  day.setHours(0, 0, 0, 0);
  return day.getTime();
}

/** The heading a meeting is listed under: Today, Yesterday, or its date ("Tue 3 Nov"). */
export function dayLabel(epochMs: number, now: number): string {
  const days = Math.round((startOfDay(now) - startOfDay(epochMs)) / DAY_MS);
  if (days === 0) return strings.today;
  if (days === 1) return strings.yesterday;
  return formatDay(epochMs);
}

/** "Mon 28 Sept · 13:51 · 12 min" */
export function meetingLine(meeting: Pick<MeetingSummary, "started_at" | "duration_ms">): string {
  return [formatDay(meeting.started_at), formatTime(meeting.started_at), formatDuration(meeting.duration_ms)]
    .filter(Boolean)
    .join(" · ");
}

/** When a chat was last used: "Today 16:40", "Yesterday 10:05", "Wed 25 Nov 12:15". */
export function chatTime(epochMs: number, now: number): string {
  return `${dayLabel(epochMs, now)} ${formatTime(epochMs)}`;
}

/** An ISO date ("2026-11-16") as its day, read in the PC's own time. */
function isoDay(iso: string): Date {
  const [year, month, day] = iso.split("-").map(Number);
  return new Date(year, month - 1, day);
}

const dayMonth = (day: Date) => day.toLocaleDateString("en-GB", { day: "numeric", month: "short" });

/** An Assistant answer's dates, as briefly as they read: "16–22 Nov", "28 Nov–4 Dec", "16 Nov",
 *  the years only when they differ; "all dates" for none (Python sends both or neither). */
export function dateRange(from: string | null, to: string | null): string {
  if (from === null || to === null) return strings.allDates;
  const [first, last] = [isoDay(from), isoDay(to)];
  if (first.getFullYear() !== last.getFullYear()) {
    const withYear = (day: Date) => day.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
    return `${withYear(first)}–${withYear(last)}`;
  }
  if (first.getMonth() !== last.getMonth()) return `${dayMonth(first)}–${dayMonth(last)}`;
  if (first.getDate() === last.getDate()) return dayMonth(first);
  return `${first.getDate()}–${dayMonth(last)}`;
}

/** A promise's due date once: a task that says it already needs no second (as the note shows it). */
export function dueOf(promise: OpenPromise): string | null {
  return promise.due && !promise.text.toLowerCase().includes(promise.due.toLowerCase()) ? promise.due : null;
}
