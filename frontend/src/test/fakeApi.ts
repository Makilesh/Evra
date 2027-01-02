import { vi } from "vitest";
import type {
  ChatMessage,
  ChatSummary,
  DocumentInfo,
  EvraApi,
  MeetingDetail,
  MeetingSummary,
  SettingsInfo,
  SetupCheck,
  Starters,
  TalkState,
  VoiceState,
} from "@/bridge";

/** The tests' today, after every fixture's day. A date shows its year only outside the year of
 *  now, so a page rendered on the real clock would read differently from 2027. */
export const TODAY = new Date(2026, 11, 6, 12, 0);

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

/** A kept chat, as `list_chats` and the Assistant's replies give it. */
export const CHAT: ChatSummary = {
  id: "c1",
  title: "Explain rank fusion",
  updated_at: new Date(2026, 10, 30, 16, 40).getTime(),
  mode: "general",
  saved: true,
  replying: false,
};

/** A message as Python's view gives it: an answer in chat c1 being prepared, unless `fields` say
 *  otherwise. Every field is there, as in the real view. */
export function chatMessage(fields: Partial<ChatMessage> & { id: string }): ChatMessage {
  return {
    chat_id: "c1",
    role: "assistant",
    mode: "general",
    kind: null,
    state: "asking",
    text: "",
    created_at: CHAT.updated_at,
    reason: null,
    sources: [],
    searches: [], skipped: [], tasks: [],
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
    seq: 0,
    spoken: false,
    ...fields,
  };
}

/** Every starter has something to show; the two about a person name Priya. */
export const STARTERS: Starters = {
  promised_this_week: true,
  overdue: true,
  decided_last_week: true,
  catch_up: { id: "p1", name: "Priya" },
  open_from_last: { id: "p1", name: "Priya" },
};

/** A PDF read through, added on the tests' today. */
export const DOCUMENT: DocumentInfo = {
  id: "d1",
  name: "Pricing.pdf",
  ext: "pdf",
  pages: 12,
  skipped_pages: 0,
  state: "ready",
  reason: null,
  added_at: new Date(2026, 11, 6, 9, 30).getTime(),
  words_only: false,
  updating: false,
};

export const SETTINGS: SettingsInfo = {
  theme: "light",
  note_model: "gemma4:12b",
  default_note_model: "gemma4:12b",
  embedding_model: "qwen3-embedding:0.6b",
  engine: "external",
  setup_profile: "",
  owner_name: "",
  web_answers: false,
  remind_at: "09:00",
  in_tray: true,
  with_windows: false,
  data_dir: "D:\\Evra\\.data\\data",
  version: "0.1.0",
  ollama_app: false,
};

/** A 12 GB card with no Ollama: Evra installs its own engine, and Best is suggested. */
export const SETUP_CHECK: SetupCheck = {
  pc: { gpu: "NVIDIA GeForce RTX 4070", gpu_vendor: "nvidia", gpu_mb: 12282, ram_mb: 32480, cores: 16, free_mb: 120_000, arch: "x64" },
  engine: { kind: "managed", available: true, found: "", usable: false, installed: false, download_mb: 554 },
  options: [
    { id: "best", runs_on: "gpu", download_mb: 9_900, disk_mb: 13_000, fits_disk: true, note_model: "gemma4:12b", embedding_model: "qwen3-embedding:0.6b", note_mb: 8_022, need_gpu_mb: 11_000, need_ram_mb: 0 },
    { id: "light", runs_on: "gpu", download_mb: 5_200, disk_mb: 8_300, fits_disk: true, note_model: "qwen3.5:4b", embedding_model: "qwen3-embedding:0.6b", note_mb: 3_324, need_gpu_mb: 5_600, need_ram_mb: 14_500 },
    { id: "transcripts", runs_on: null, download_mb: 740, disk_mb: 3_480, fits_disk: true, note_model: "", embedding_model: "", note_mb: 0, need_gpu_mb: 0, need_ram_mb: 0 },
  ],
  recommended: "best",
  speech_mb: 740,
};

/** The voices on this PC, the first one chosen. */
export const VOICES: VoiceState = {
  ready: true,
  voice: "voice-1",
  starts_in: "general",
  voices: [1, 2, 3, 4].map((n) => ({ id: `voice-${n}`, name: `Voice ${n}` })),
  download_mb: 0,
  download: { state: "idle", done: 0, total: 0, reason: "" },
  playing: "",
  credits: ["The voice engine (CC BY 4.0).", "Voice 1 is a reading (CC0)."],
};

/** A new PC: none of the voices is on it. */
export const VOICES_MISSING: VoiceState = { ...VOICES, ready: false, download_mb: 103 };

/** A talk in chat c1, listening, unless `fields` say otherwise. */
export function talkState(fields: Partial<TalkState> = {}): TalkState {
  return { state: "listening", chat_id: "c1", mic: "Headset (Jabra)", ended: "", problem: "", searching: false, mode: "general", seconds: 0, ...fields };
}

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
    write_chat_note: vi.fn(async () => ({ ok: true, meeting_id: "m1" })),
    rename_meeting: vi.fn(async () => ({ ok: true })),
    set_item_status: vi.fn(async () => ({ ok: true })),
    undo_task: vi.fn(async () => ({ ok: true })),
    remind_of_task: vi.fn(async () => ({ ok: true })),
    list_promises: vi.fn(async () => ({ you: [], them: [], set_aside: [] })),
    save_notes: vi.fn(async () => ({ ok: true })),
    recording_state: vi.fn(async () => ({ state: "idle" as const })),
    get_settings: vi.fn(async () => SETTINGS),
    set_theme: vi.fn(async () => ({ ok: true })),
    set_note_model: vi.fn(async () => ({ ok: true })),
    list_note_models: vi.fn(async () => ({ ok: true, models: ["gemma4:12b", "qwen3.5:9b"] })),
    open_data_folder: vi.fn(async () => ({ ok: true })),
    open_link: vi.fn(async () => ({ ok: true })),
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
    list_chats: vi.fn(async () => []),
    open_chat: vi.fn(async () => null),
    assistant_starters: vi.fn(async () => STARTERS),
    // A question asked starts its reply: in a new chat (c1) unless one is named.
    ask_assistant: vi.fn(async (chatId: string | null, mode: ChatMessage["mode"], text: string) => ({
      ok: true,
      chat: { ...CHAT, id: chatId ?? CHAT.id, mode, replying: true },
      question: chatMessage({ id: "q1", chat_id: chatId ?? CHAT.id, role: "user", mode, state: "sent", text }),
      answer: chatMessage({ id: "a1", chat_id: chatId ?? CHAT.id, mode }),
    })),
    stop_reply: vi.fn(async () => ({ ok: true })),
    regenerate: vi.fn(async () => ({ ok: false, reason: "unknown" as const })),
    choose: vi.fn(async () => ({ ok: false, reason: "unknown" as const })),
    rename_chat: vi.fn(async () => ({ ok: true })),
    delete_chat: vi.fn(async () => ({ ok: true })),
    continue_chat: vi.fn(async () => ({ ok: false, reason: "unknown" as const })),
    prepare_assistant: vi.fn(async () => ({ ok: true })),
    start_ollama: vi.fn(async () => ({ ok: true, result: "running" as const })),
    set_title_bar: vi.fn(async () => ({ ok: true })),
    // Set up already, unless a test says otherwise: the window opens at its meetings.
    setup_state: vi.fn(async () => ({ done: true, profile: "", run: null, check: null })),
    check_setup: vi.fn(async () => ({ ok: true as const, ...SETUP_CHECK })),
    start_setup: vi.fn(async () => ({ ok: true })),
    stop_setup: vi.fn(async () => ({ ok: true })),
    skip_setup: vi.fn(async () => ({ ok: true })),
    // Python tidies a name as it keeps it.
    set_owner_name: vi.fn(async (name: string) => ({ ok: true, name: name.split(/\s+/).filter(Boolean).join(" ") })),
    set_web_answers: vi.fn(async () => ({ ok: true })),
    set_reminder_time: vi.fn(async () => ({ ok: true })),
    set_in_tray: vi.fn(async () => ({ ok: true })),
    set_with_windows: vi.fn(async () => ({ ok: true })),
    guess_owner_name: vi.fn(async () => ({ name: "" })),
    choose_mic: vi.fn(async () => ({ ok: true })),
    list_documents: vi.fn(async () => []),
    // The picker cancelled, unless a test says otherwise.
    add_documents: vi.fn(async () => ({ added: [], refused: [] })),
    remove_document: vi.fn(async () => ({ ok: true })),
    open_document: vi.fn(async () => ({ ok: true })),
    check_mic: vi.fn(async () => ({ ok: true })),
    stop_mic_check: vi.fn(async () => ({ ok: true })),
    open_mic_settings: vi.fn(async () => ({ ok: true })),
    voice_state: vi.fn(async () => VOICES_MISSING),
    download_voices: vi.fn(async () => ({ ok: true })),
    stop_voice_download: vi.fn(async () => ({ ok: true })),
    play_voice: vi.fn(async () => ({ ok: true })),
    stop_voice: vi.fn(async () => ({ ok: true })),
    set_voice: vi.fn(async () => ({ ok: true })),
    set_talk_starts_in: vi.fn(async () => ({ ok: true })),
    // It listens at once: how it goes from there comes as events.
    talk_start: vi.fn(async (chatId: string | null) => ({ ok: true, chat: { ...CHAT, id: chatId ?? CHAT.id } })),
    talk_mode: vi.fn(async () => ({ ok: true })),
    talk_say: vi.fn(async () => ({ ok: true })),
    talk_skip: vi.fn(async () => ({ ok: true })),
    talk_end: vi.fn(async () => ({ ok: true })),
    talk_state: vi.fn(async () => null),
    ...overrides,
  };
}
