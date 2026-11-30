import { vi } from "vitest";
import type { EvraApi, MeetingDetail, MeetingSummary } from "@/bridge";

export const MEETING: MeetingSummary = {
  id: "m1",
  title: "Weekly 1:1",
  started_at: new Date(2026, 8, 28, 13, 51).getTime(),
  duration_ms: 720_000,
  state: "ready",
  has_note: true,
  with_name: null,
};

export const DETAIL: MeetingDetail = {
  meeting: MEETING,
  utterances: [
    { id: "u1", channel: 1, speaker: "Them", start_ms: 65_000, end_ms: 70_000, text: "Marketing wants October 14." },
    { id: "u2", channel: 0, speaker: "You", start_ms: 110_000, end_ms: 114_000, text: "I'll send the proposal by Thursday." },
  ],
  note: {
    model: "gemma4:12b",
    sections: [
      {
        id: "summary",
        title: "Summary",
        blocks: [{ text: "Launch moves to October 14.", citations: [{ utterance_id: "u1", start_ms: 65_000 }] }],
      },
      {
        id: "action_items",
        title: "Action items",
        blocks: [
          { text: "You: send the proposal by Thursday.", citations: [{ utterance_id: "u2", start_ms: 110_000 }] },
        ],
      },
    ],
  },
  questions: [],
  notes: [],
  with: null,
};

export function makeFakeApi(overrides: Partial<EvraApi> = {}): EvraApi {
  return {
    ping: vi.fn(async (message: string) => ({ reply: `pong: ${message}` })),
    app_info: vi.fn(async () => ({ name: "Evra", version: "0.1.0" })),
    request_hello: vi.fn(async () => null),
    list_meetings: vi.fn(async () => [MEETING]),
    get_meeting: vi.fn(async (id: string) => (id === MEETING.id ? DETAIL : null)),
    list_mics: vi.fn(async () => ({
      default: "Headset (realme Buds Air7)",
      mics: ["Headset (realme Buds Air7)", "Microphone Array (Realtek(R) Audio)"],
      chosen: "",
    })),
    start_recording: vi.fn(async () => ({ ok: true, meeting_id: "m2" })),
    stop_recording: vi.fn(async () => ({ ok: true })),
    write_note: vi.fn(async () => ({ ok: true })),
    rename_meeting: vi.fn(async () => ({ ok: true })),
    set_item_status: vi.fn(async () => ({ ok: true })),
    list_promises: vi.fn(async () => ({ you: [], them: [], set_aside: [] })),
    save_notes: vi.fn(async () => ({ ok: true })),
    recording_state: vi.fn(async () => ({ state: "idle" as const })),
    get_settings: vi.fn(async () => ({
      theme: "light" as const,
      note_model: "gemma4:12b",
      default_note_model: "gemma4:12b",
      data_dir: "D:\\Evra\\.data\\data",
      version: "0.1.0",
    })),
    set_theme: vi.fn(async () => ({ ok: true })),
    set_note_model: vi.fn(async () => ({ ok: true })),
    list_note_models: vi.fn(async () => ({ ok: true, models: ["gemma4:12b", "qwen3.5:9b"] })),
    open_data_folder: vi.fn(async () => ({ ok: true })),
    ask_meeting: vi.fn(async (_meetingId: string, question: string) => ({
      ok: true,
      question: { id: "q1", text: question, asked_at: 1, state: "asking" as const, points: [], excerpt: false },
    })),
    prepare_ask: vi.fn(async () => ({ ok: true })),
    list_people: vi.fn(async () => []),
    set_meeting_person: vi.fn(async (_meetingId: string, name: string | null) => ({
      ok: true,
      with: name ? { id: "p1", name } : null,
    })),
    rename_person: vi.fn(async () => ({ ok: true })),
    remove_person: vi.fn(async () => ({ ok: true })),
    person_page: vi.fn(async () => null),
    write_brief: vi.fn(async () => ({ ok: true })),
    ...overrides,
  };
}
