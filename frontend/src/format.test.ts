import { describe, expect, it } from "vitest";
import { chatTime, dateRange, dayLabel, formatClock, formatDuration, formatTime, meetingLine } from "@/format";
import { MEETING } from "@/test/fakeApi";

describe("formatClock", () => {
  it("shows minutes and seconds, and hours only when needed", () => {
    expect(formatClock(0)).toBe("00:00");
    expect(formatClock(65_000)).toBe("01:05");
    expect(formatClock(3_725_000)).toBe("1:02:05");
    expect(formatClock(-5)).toBe("00:00");
  });
});

describe("formatDuration", () => {
  it("rounds to minutes", () => {
    expect(formatDuration(720_000)).toBe("12 min");
    expect(formatDuration(20_000)).toBe("<1 min");
    expect(formatDuration(null)).toBe("");
  });
});

describe("formatTime", () => {
  it("shows the 24-hour time", () => {
    expect(formatTime(new Date(2026, 8, 28, 13, 51).getTime())).toBe("13:51");
    expect(formatTime(new Date(2026, 8, 28, 9, 5).getTime())).toBe("09:05");
  });
});

describe("dayLabel", () => {
  const now = new Date(2026, 10, 10, 0, 30).getTime();

  it("says Today and Yesterday across midnight", () => {
    expect(dayLabel(new Date(2026, 10, 10, 0, 10).getTime(), now)).toBe("Today");
    expect(dayLabel(new Date(2026, 10, 9, 23, 50).getTime(), now)).toBe("Yesterday");
  });

  it("gives older days their weekday and date", () => {
    expect(dayLabel(new Date(2026, 10, 3, 9, 30).getTime(), now)).toBe("Tue 3 Nov");
  });

  it("adds the year to a day of another year, which would read as this year's", () => {
    expect(dayLabel(new Date(2025, 10, 3, 9, 30).getTime(), now)).toBe("Mon 3 Nov 2025");
    const newYear = new Date(2026, 0, 1, 9, 0).getTime();
    expect(dayLabel(new Date(2025, 11, 31, 18, 0).getTime(), newYear)).toBe("Yesterday");
    expect(dayLabel(new Date(2025, 11, 30, 18, 0).getTime(), newYear)).toBe("Tue 30 Dec 2025");
  });
});

describe("meetingLine", () => {
  const now = new Date(2026, 10, 10, 15, 0).getTime();

  it("gives the day, the time and the length", () => {
    expect(meetingLine(MEETING, now)).toMatch(/^Mon 28 Sept? · 13:51 · 12 min$/);
    expect(meetingLine({ ...MEETING, duration_ms: null }, now)).toMatch(/^Mon 28 Sept? · 13:51$/);
  });

  it("adds the year to a meeting of another year", () => {
    expect(meetingLine(MEETING, new Date(2027, 0, 5).getTime())).toMatch(/^Mon 28 Sept? 2026 · 13:51 · 12 min$/);
  });
});

describe("dateRange", () => {
  const now = new Date(2026, 11, 6, 12, 0).getTime();

  it("says an answer's dates as briefly as they read", () => {
    expect(dateRange("2026-11-16", "2026-11-22", now)).toBe("16–22 Nov");
    expect(dateRange("2026-11-16", "2026-11-16", now)).toBe("16 Nov");
    expect(dateRange("2026-11-28", "2026-12-04", now)).toBe("28 Nov–4 Dec");
    expect(dateRange("2026-12-28", "2027-01-03", now)).toBe("28 Dec 2026–3 Jan 2027");
    expect(dateRange(null, null, now)).toBe("all dates");
  });

  it("adds the year to a range of another year: last November isn't this one", () => {
    expect(dateRange("2025-11-01", "2025-11-30", now)).toBe("1–30 Nov 2025");
    expect(dateRange("2025-11-16", "2025-11-16", now)).toBe("16 Nov 2025");
    expect(dateRange("2025-11-28", "2025-12-04", now)).toBe("28 Nov–4 Dec 2025");
    expect(dateRange("2027-01-04", "2027-01-10", now)).toBe("4–10 Jan 2027");
  });
});

describe("chatTime", () => {
  it("says when a chat was last used", () => {
    const now = new Date(2026, 10, 27, 17, 0).getTime();
    expect(chatTime(new Date(2026, 10, 27, 16, 40).getTime(), now)).toBe("Today 16:40");
    expect(chatTime(new Date(2026, 10, 26, 10, 5).getTime(), now)).toBe("Yesterday 10:05");
    expect(chatTime(new Date(2026, 10, 25, 12, 15).getTime(), now)).toBe("Wed 25 Nov 12:15");
    expect(chatTime(new Date(2025, 10, 25, 12, 15).getTime(), now)).toBe("Tue 25 Nov 2025 12:15");
  });
});
