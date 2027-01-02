// Times and dates as the window shows them (en dash between two dates: "16–22 Nov").
import type { ChatTask, MeetingSummary, OpenPromise } from "@/bridge";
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

/** "Tue 3 Nov"; a day of another year than now's adds it ("Mon 3 Nov 2025"): a date without its
 *  year reads as this year's. */
function formatDay(epochMs: number, now: number): string {
  const day = new Date(epochMs);
  const date = day.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
  return day.getFullYear() === new Date(now).getFullYear() ? date : `${date} ${day.getFullYear()}`;
}

function startOfDay(epochMs: number): number {
  const day = new Date(epochMs);
  day.setHours(0, 0, 0, 0);
  return day.getTime();
}

/** The heading a meeting is listed under: Today, Yesterday (Tomorrow, for a reminder), or its date ("Tue 3 Nov", "Mon 3 Nov
 *  2025" in another year). Every day reads differently, so no two days share a heading. */
export function dayLabel(epochMs: number, now: number): string {
  const days = Math.round((startOfDay(now) - startOfDay(epochMs)) / DAY_MS);
  if (days === 0) return strings.today;
  if (days === 1) return strings.yesterday;
  if (days === -1) return strings.tomorrow;
  return formatDay(epochMs, now);
}

/** "Mon 28 Sept · 13:51 · 12 min"; "Sun 28 Sept 2025 · 13:51 · 12 min" in another year. */
export function meetingLine(meeting: Pick<MeetingSummary, "started_at" | "duration_ms">, now: number): string {
  return [formatDay(meeting.started_at, now), formatTime(meeting.started_at), formatDuration(meeting.duration_ms)]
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

/** An Assistant answer's dates, as briefly as they read: "16–22 Nov", "28 Nov–4 Dec", "16 Nov";
 *  the year after them when it isn't now's ("1–30 Nov 2025"), and on both ends when they span
 *  two; "all dates" for none (Python sends both or neither). */
export function dateRange(from: string | null, to: string | null, now: number): string {
  if (from === null || to === null) return strings.allDates;
  const [first, last] = [isoDay(from), isoDay(to)];
  if (first.getFullYear() !== last.getFullYear()) {
    const withYear = (day: Date) => day.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
    return `${withYear(first)}–${withYear(last)}`;
  }
  const year = first.getFullYear() === new Date(now).getFullYear() ? "" : ` ${first.getFullYear()}`;
  if (first.getMonth() !== last.getMonth()) return `${dayMonth(first)}–${dayMonth(last)}${year}`;
  if (first.getDate() === last.getDate()) return `${dayMonth(first)}${year}`;
  return `${first.getDate()}–${dayMonth(last)}${year}`;
}

/** When a chat's task is due, by the day Python read; in the owner's words when it read none. */
export function dueWhen(task: ChatTask, now: number): string | null {
  if (task.due_at !== null) return chatTime(task.due_at, now);
  return task.due_on !== null ? dayLabel(isoDay(task.due_on).getTime(), now) : task.due;
}

/** A promise's due date once: a task that says it already needs no second (as the note shows it). */
export function dueOf(promise: OpenPromise): string | null {
  return promise.due && !promise.text.toLowerCase().includes(promise.due.toLowerCase()) ? promise.due : null;
}

/** A passage's place on its chip, as Python's `documents.passages.place` words it: "p. 4",
 *  "slide 7", a Word or Markdown file's last heading, else "Part 2". */
export function passagePlace({ ext, page, heading, part }: { ext: string; page: number | null; heading: string; part: number }): string {
  const kind = ext.toLowerCase().replace(/^\.+/, "");
  if (kind === "pdf" && page !== null) return `p. ${page}`;
  if (kind === "pptx" && page !== null) return `slide ${page}`;
  if ((kind === "docx" || kind === "md") && heading) return heading.split(" \u203a ").at(-1) as string;
  return `Part ${part}`;
}
