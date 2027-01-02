// Python <-> React bridge (BUILD.md §4, D5; M3c spec §3.2-3.3).
// JS -> Python: window.pywebview.api.<method>(...) returns a Promise.
// Python -> JS: Python runs window.__evraEmit(name, payload).

export interface AppInfo {
  name: string;
  version: string;
}

export interface PingReply {
  reply: string;
}

export type RecordingPhase = "idle" | "loading" | "recording" | "stopping" | "processing";

export interface RecordingState {
  state: RecordingPhase;
  meeting_id?: string;
  started_at?: number | null;
}

export interface Levels {
  you: number;
  them: number;
}

export interface MeetingSummary {
  id: string;
  title: string;
  started_at: number;
  duration_ms: number | null;
  state: string;
  has_note: boolean;
  /** Who the 1:1 was with, once the owner has said. */
  with_name: string | null;
  /** A talk with Evra, copied from its chat when its note was written. */
  talk?: boolean;
}

/** Someone the owner named as who a 1:1 was with. Never the owner, who shows as "You". */
export interface Person {
  id: string;
  name: string;
}

/** Someone named, as `list_people` lists them: when their newest 1:1 started (epoch ms), or
 *  null when no 1:1 is linked to them now. */
export interface PersonSummary extends Person {
  last_met: number | null;
}

/** Why Python refused a name: someone else has it, "You" is the owner's, it is empty or longer
 *  than 80 characters, or there is no such person. */
export type NameRefusal = "taken" | "reserved" | "invalid" | "unknown";

export interface WithReply {
  ok: boolean;
  reason?: "reserved" | "invalid";
  /** Only when ok: who the 1:1 is with now, or null for no one. */
  with?: Person | null;
}

export interface NameReply {
  ok: boolean;
  reason?: NameRefusal;
}

export interface Utterance {
  id: string;
  channel: number;
  speaker: string;
  start_ms: number;
  end_ms: number;
  text: string;
}

export interface Citation {
  utterance_id: string;
  start_ms: number;
}

export type ItemKind = "action_item" | "decision" | "open_question";

/** An action item is ticked done, or dismissed; a decision or a question stays open. */
export type ItemStatus = "open" | "done" | "dismissed";

/** A record behind a point in a decisions, action items or open questions section. */
export interface NoteItem {
  id: string;
  kind: ItemKind;
  status: ItemStatus;
  owner: string | null;
  due: string | null;
  /** When its reminder comes, for a next step that is a task too. */
  remind_at?: number | null;
}

/** An action item that "You" or "Them" took on, in a 1:1's current note (Plan C): open, or set
 *  aside as not a promise when `list_promises` gives it in `set_aside`. */
export interface OpenPromise {
  id: string;
  /** The task itself: the list it is in says who took it on. */
  text: string;
  due: string | null;
  owner: "You" | "Them";
  /** Null for a task said in a chat. */
  meeting_id: string | null;
  /** Or its chat's title, "" once that is gone. */
  meeting_title: string;
  started_at: number;
  /** Who the 1:1 was with, once the owner has said. */
  person: Person | null;
  /** The chat it was said in; null once that is gone, or for one that was not saved. */
  chat_id?: string | null;
  /** Who does it or whom it is for, as said in the chat, when that is no person the owner named. */
  who?: string | null;
  /** A reminder still to come. */
  remind_at?: number | null;
  /** The first line of the meeting's transcript it cites, and when that line starts. */
  utterance_id: string | null;
  start_ms: number | null;
}

/** Every open promise, newest meeting first: what you promised, and what they did. */
export interface PromiseLists {
  you: OpenPromise[];
  them: OpenPromise[];
  /** Those set aside as not promises, the most recently set aside first. Each one's owner says
   *  the list it goes back to. */
  set_aside: OpenPromise[];
}

export interface NoteBlock {
  text: string;
  citations: Citation[];
  /** Only on a point that comes from a record (action items, decisions, open questions). */
  item?: NoteItem;
  /** Only on a point from the owner's notes: the typed line it rests on (RB40). */
  user_quote?: { id: string; text: string };
}

export interface NoteSection {
  id: string;
  title: string;
  blocks: NoteBlock[];
}

export interface Note {
  model: string;
  sections: NoteSection[];
  /** How many points the check removed: the note's own and its records'. */
  dropped?: number;
  /** What couldn't be made at all: lists by their section's title, and long-call parts. */
  missing?: { lists: string[]; parts: { start_ms: number; end_ms: number }[] };
}

/** A line the owner typed in My notes (BUILD.md §7.1). */
export interface NoteLine {
  /** The window's own, unique in the meeting's pad. */
  id: string;
  text: string;
  /** Epoch ms: when the line first got more than spaces. It never changes. */
  captured_at: number | null;
  /** It got a paste of more than 500 characters: context, never linked to the transcript. */
  pasted: boolean;
  /** From Python: ms into the call. */
  captured_ms?: number | null;
  /** From Python, once a note is written: the transcript lines it is linked to, in the call's order. */
  aligned?: { utterance_id: string; start_ms: number }[];
}

export interface MeetingDetail {
  meeting: MeetingSummary;
  utterances: Utterance[];
  note: Note | null;
  /** Oldest first. */
  questions: Question[];
  /** The owner's typed lines, in the pad's order. */
  notes: NoteLine[];
  /** Who the 1:1 was with: its "Them" lines and records then show their name. */
  with: Person | null;
}

export interface MicList {
  default: string;
  mics: string[];
  chosen: string;
}

export interface StartReply {
  ok: boolean;
  meeting_id?: string;
  reason?: string;
  error?: string;
  hint?: string;
}

export interface OkReply {
  ok: boolean;
}

/** set_owner_name: the name as Python keeps it (spaces tidied), or refused (too long). */
export interface OwnerNameReply {
  ok: boolean;
  name?: string;
}

/** guess_owner_name: the name Windows has for the owner, tidied; "" when it has none worth
 *  offering (none at all, an email address, or a DOMAIN\user sign-in). */
export interface OwnerNameGuess {
  name: string;
}

/** check_mic: a microphone that can't be opened says why ("mic"), with what to do (`hint`). */
export interface MicCheckReply {
  ok: boolean;
  reason?: "busy" | "closing" | "mic" | "invalid";
  error?: string;
  hint?: string;
}

export type NoteFailureReason =
  | "engine_down"
  | "ollama_down"
  | "model_missing"
  | "cloud_model"
  | "too_long"
  | "cut_off"
  | "invalid"
  | "nothing_supported"
  | "timeout"
  | "no_transcript"
  | "llm_error";

export type QuestionState = "asking" | "answered" | "not_found" | "unchecked" | "failed";

/** A question fails for the note's reasons, or because Evra closed while answering it. */
export type AskFailureReason = NoteFailureReason | "interrupted";

/** Why Python did not take a question (nothing was stored): bad input, a recording or a note being
 *  written meanwhile, another question or an Assistant reply, or nothing transcribed. */
export type AskRefusal = "invalid" | "recording" | "note" | "busy" | "no_transcript";

/** A question about one meeting. Its answer is points cited like a note's. */
export interface Question {
  id: string;
  text: string;
  asked_at: number;
  state: QuestionState;
  /** Only when failed. */
  reason?: AskFailureReason;
  points: NoteBlock[];
  /** The call was too long to read whole, so only the parts matching the question were read. */
  excerpt: boolean;
  /** Only when answered. */
  model?: string;
}

export interface AskReply {
  ok: boolean;
  reason?: AskRefusal;
  /** Stored and "asking"; the answer arrives as `question.updated`. */
  question?: Question;
}

export interface QuestionUpdated {
  meeting_id: string;
  question: Question;
}

// --- The Assistant (Task 9's views, field for field). A chat's answer is written as events:
// `assistant.delta` pieces of a General answer's text, `assistant.updated` the whole message
// (a stage, Stop, the stored outcome), then `chats.changed` once its reply is over.

export type ChatMode = "meetings" | "general";
/** Final: answered, not_found, unchecked, stopped, failed, removed, and a talk's cut (off) and
 *  skipped (before any sound). Live: sent, asking, streaming. */
export type MessageState =
  | "sent"
  | "asking"
  | "streaming"
  | "answered"
  | "not_found"
  | "unchecked"
  | "stopped"
  | "failed"
  | "removed"
  | "cut"
  | "skipped";
export type AnswerKind = "list" | "topic" | "detail" | "catchup" | "general" | "ask_back" | "decline" | "answer" | "reminded";
/** A task said in a chat, as shown under the turn that added, changed or set it aside. */
export interface ChatTask {
  id: string;
  /** Null when the chat is not saved: the task is kept all the same. */
  chat_id: string | null;
  text: string;
  /** When it is due, in the owner's words, and the day and moment read from them. */
  due: string | null;
  due_on: string | null;
  due_at: number | null;
  /** A time was given, or a reminder asked for, that Evra could not read a time from. */
  ask: boolean;
  status: ItemStatus;
  remind_at: number | null;
  /** The turn changed or set aside a task from before: Undo puts it back. */
  changed: boolean;
}

/** Why Python did not take a question: bad input, a recording or a note being written, another
 *  reply (`busy_chat` names its chat; none when the Ask tab's question holds the slot), no such
 *  chat or message. */
export type AssistantRefusal = "invalid" | "recording" | "note" | "busy" | "unknown";
export type Stage = "loading" | "folding" | "planning" | "searching" | "reading" | "checking" | "writing";
export type Preset = "promised_this_week" | "overdue" | "decided_last_week" | "catch_up" | "open_from_last";
export type Steer = "again" | "shorter" | "longer";

/** One web source behind a General answer, numbered as its [n] citations are. */
export interface WebSource {
  n: number;
  tool: string;
  title: string;
  url: string;
  site: string;
  date: string;
}

/** A chat as the Chats list shows it; `replying` while its answer is being written. */
export interface ChatSummary {
  id: string;
  title: string;
  updated_at: number;
  mode: ChatMode;
  saved: boolean;
  replying: boolean;
}

/** A decision or an open question in a list answer. */
export interface RecordRow {
  id: string;
  kind: "decision" | "open_question";
  text: string;
  meeting_id: string;
  meeting_title: string;
  started_at: number;
  person: Person | null;
  utterance_id: string | null;
  start_ms: number | null;
}

/** One list of a list answer. Its rows by `what`: promise ids (drawn from the window's one list
 *  of promises), records, or meetings. `from` and `to` are ISO dates. */
export interface AnswerList {
  what: "promises" | "decisions" | "open_questions" | "meetings";
  count: number;
  meetings: number;
  side: "you" | "them" | "both";
  overdue: boolean;
  from: string | null;
  to: string | null;
  rows: string[] | RecordRow[] | MeetingSummary[];
}

/** A document passage a point cites. `text` is null and `removed` true once its document is gone. */
export interface CitedPassage {
  document_id: string;
  chunk_id: string;
  name: string;
  ext: string;
  page: number | null;
  heading: string;
  part: number;
  text: string | null;
  removed: boolean;
}

/** A checked point of a topic, detail or catch-up answer, with the meetings, lines and passages it
 *  cites. */
export interface AnswerPoint {
  text: string;
  meetings: { id: string; title: string; started_at: number }[];
  lines: { utterance_id: string; meeting_id: string; start_ms: number; speaker: string; text: string }[];
  /** Missing on answers stored before documents. */
  passages?: CitedPassage[];
}

export type Choice =
  | { kind: "person"; person_id: string; name: string }
  | { kind: "dates"; when: "this_week" | "last_week" | "this_month" }
  | { kind: "meeting"; meeting_id: string; title: string; started_at: number };

export type Chip = { chip: "only_overdue" | "theirs_only" | "mine_only" } | { chip: "catch_up"; person_id: string; name: string };

/** A question or an answer as the thread shows it. A My meetings answer's `text` is "": the window
 *  draws it from its points and lists. */
export interface ChatMessage {
  id: string;
  chat_id: string;
  role: "user" | "assistant";
  mode: ChatMode;
  kind: AnswerKind | null;
  state: MessageState;
  text: string;
  created_at: number;
  reason: string | null;
  /** The web sources of a General answer, [] when it used none. */
  sources: WebSource[];
  /** The web searches made for it, as Evra wrote them: the tool, and what it was asked. */
  searches: { tool: string; text: string }[];
  /** Pasted links that could not be read: the site and why (an error code), [] for none. */
  skipped: { site: string; why: string }[];
  tasks: ChatTask[];
  stage: Stage | null;
  stages: { stage: Stage; count: number | null }[];
  /** `documents`: how many documents were searched, only when any were. A "passages" answer read
   *  no meeting: only documents. */
  coverage: {
    searched: number;
    read: number;
    from: string | null;
    to: string | null;
    source: "notes" | "lines" | "passages";
    documents?: number;
  } | null;
  points: AnswerPoint[];
  lists: AnswerList[];
  ask: "who" | "when" | "which_meeting" | null;
  choices: Choice[];
  chips: Chip[];
  offer: ChatMode | null;
  dropped: number;
  cpu: boolean;
  model: string | null;
  /** The reply's live events this copy reflects (each stage, Stop and delta, counted from 1);
   *  0 once stored. A live copy's text is only what those events sent. */
  seq: number;
  /** Said in a talk: a question by voice, or an answer given in one. */
  spoken: boolean;
  /** Only while an answer is being said: how many characters of its text have begun to sound. */
  said?: number;
}

/** A chat with its messages, and its summary's share of its room once that nears full. */
export interface OpenChat {
  chat: ChatSummary;
  messages: ChatMessage[];
  meter: number | null;
  /** The meeting that holds the note of its talk, once one is written. */
  note_id?: string | null;
}

/** Which starter questions have something to show, and whom the two about a person name. */
export interface Starters {
  promised_this_week: boolean;
  overdue: boolean;
  decided_last_week: boolean;
  catch_up: Person | null;
  open_from_last: Person | null;
}

/** Asked (a new question and its answer, stored at once), or refused. */
export interface AssistantReply {
  ok: boolean;
  reason?: AssistantRefusal;
  busy_chat?: { id: string; title: string };
  chat?: ChatSummary;
  question?: ChatMessage;
  answer?: ChatMessage;
}

export interface AssistantOk {
  ok: boolean;
  reason?: AssistantRefusal;
}

export interface ContinueReply extends AssistantOk {
  /** Only when ok: the new chat, which carries this one's summary. */
  chat?: ChatSummary;
}

export interface AssistantDelta {
  chat_id: string;
  message_id: string;
  /** This event's place in its reply's count: it follows the copy whose seq is one less. */
  seq: number;
  text: string;
  /** Always empty in this step: thinking is off. */
  thinking: string;
}

export interface AssistantUpdated {
  chat_id: string;
  message: ChatMessage;
}

export interface RecordingFinished {
  meeting_id: string;
  utterances: number;
  failed_segments: number;
  hints: string[];
}

export interface NoteFailed {
  meeting_id: string;
  reason: NoteFailureReason;
  model?: string;
}

/** Evra named a meeting from its note (it only replaces the "Recording …" placeholder). */
export interface MeetingRenamed {
  meeting_id: string;
  title: string;
}

/** "system" is Match Windows: it follows Windows' light or dark app mode. */
export type Theme = "light" | "dark" | "system";

export interface SettingsInfo {
  theme: Theme;
  note_model: string;
  default_note_model: string;
  embedding_model: string;
  /** "managed": Evra's own copy of Ollama, which first-run setup installed; "external": the owner's. */
  engine: EngineKind;
  /** The setup chosen: "best", "light", "transcripts", "later" (put off), or "" (by hand). */
  setup_profile: string;
  /** What Evra calls the owner ("" for no name): asked on the welcome card, changed in Settings. */
  owner_name: string;
  /** General may look things up on the allowed web sources (off until the owner turns it on). */
  web_answers: boolean;
  /** When a reminder comes on a day said with no time: "09:00". */
  remind_at: string;
  /** Closing the window keeps Evra by the clock while a reminder waits. */
  in_tray: boolean;
  /** Evra starts by the clock when the owner signs in to Windows. */
  with_windows: boolean;
  data_dir: string;
  version: string;
  /** The owner's own Ollama is installed, and the settings use it: Evra can start it. */
  ollama_app: boolean;
}

/** Starting the owner's Ollama: "running" (it was), "started", or why not. */
export interface OllamaStartReply {
  ok: boolean;
  result: "running" | "started" | "not_installed" | "no_answer" | "failed" | "not_theirs";
}

export type EngineKind = "external" | "managed";

/** "Set up later" and "Transcripts only" set up no AI model: recordings keep only their
 *  transcript, and get no note (config.py NO_MODEL_SETUPS). */
export function notesOff(settings: Pick<SettingsInfo, "setup_profile"> | null | undefined): boolean {
  return settings?.setup_profile === "later" || settings?.setup_profile === "transcripts";
}

// --- First-run setup (evra.setup): the PC, the setups it can run, and a run of downloads ---

/** A setup the check offers: a profile of models.yaml, or "transcripts" (no AI model). */
export interface SetupOption {
  id: string;
  /** Where its note model runs on this PC; null when it cannot run here well. */
  runs_on: "gpu" | "cpu" | null;
  /** What setting it up still downloads, in MB (10^6 bytes). */
  download_mb: number;
  disk_mb: number;
  fits_disk: boolean;
  note_model: string;
  embedding_model: string;
  /** The note model's download, 0 when it is on this PC already. */
  note_mb: number;
  /** What it needs to run (MiB, as Windows reports them): graphics memory on the card, and PC
   * memory on the processor (0 when it is never run there). Both 0 for transcripts only. */
  need_gpu_mb: number;
  need_ram_mb: number;
}

export interface SetupCheck {
  pc: { gpu: string; gpu_vendor: string; gpu_mb: number; ram_mb: number; cores: number; free_mb: number; arch: string };
  engine: {
    kind: EngineKind;
    /** Evra can run its own copy here (an x64 PC). */
    available: boolean;
    /** The owner's Ollama's version, "" when none answered. */
    found: string;
    usable: boolean;
    /** Ollama is installed for this user, answering or not. */
    installed: boolean;
    /** What installing Evra's copy downloads, in MB; 0 with the owner's Ollama, or once installed. */
    download_mb: number;
  };
  options: SetupOption[];
  recommended: string;
  speech_mb: number;
}

export type CheckSetupReply = ({ ok: true } & SetupCheck) | { ok: false };

export type SetupStepKind = "speech" | "engine" | "note_model" | "embedding_model" | "check";

export interface SetupStep {
  id: string;
  kind: SetupStepKind;
  model: string;
  state: "waiting" | "active" | "done" | "failed";
  /** Bytes. */
  done: number;
  total: number;
  /** "unpacking" or "checking" after a download, before the step is done; "" otherwise. */
  stage: string;
}

export type SetupFailure = "network" | "disk" | "not_found" | "engine" | "damaged" | "check" | "busy" | "error";

export interface SetupResult {
  speech?: boolean;
  search?: boolean;
  notes?: {
    ok: boolean;
    /** Where the note model runs: fully on the graphics card, partly, or on the processor. */
    place: "gpu" | "partial" | "cpu" | null;
    gpu_share: number | null;
    load_s: number;
    answer_s: number;
    tokens_per_s: number;
  };
  /** A lighter setup this PC runs, when the note model is slower than its setup expects. */
  lighter?: string | null;
}

export interface SetupRun {
  state: "idle" | "running" | "stopping" | "stopped" | "failed" | "done";
  profile: string;
  steps: SetupStep[];
  failure: SetupFailure | null;
  result: SetupResult;
}

export interface SetupState {
  /** Setup is behind the owner: finished, put off, or an install from before it. */
  done: boolean;
  profile: string;
  run: SetupRun | null;
  check: SetupCheck | null;
}

/** One step's bytes, a few times a second. */
export interface SetupProgress {
  step: string;
  done: number;
  total: number;
}

export type SetupRefusal = "busy" | "running" | "unknown" | "disk" | "invalid";

export interface SetupStartReply {
  ok: boolean;
  reason?: SetupRefusal;
}

export interface NoteModels {
  ok: boolean;
  models: string[];
}

// --- Documents (evra.services.documents): the owner's files the Assistant searches too ---

/** Why a file was not added. */
export type RefusalCode = "wrong_type" | "too_big" | "too_many_pages" | "locked" | "damaged" | "duplicate" | "full";

/** A document as `list_documents` gives it, newest first, field for field. */
export interface DocumentInfo {
  id: string;
  /** The file's own name, as it was added. */
  name: string;
  ext: "pdf" | "docx" | "pptx" | "md" | "txt";
  /** Pages (PDF) or slides (PowerPoint); 0 for Word, Markdown and text. */
  pages: number;
  skipped_pages: number;
  state: "waiting" | "reading" | "ready" | "failed";
  /** Only when failed: "no_text", "locked" or "damaged". */
  reason: string | null;
  added_at: number;
  /** Ready, but searched by its words only: the AI engine hasn't read it yet. */
  words_only: boolean;
  /** Ready, read by another embedding model than the one set now: being read again. */
  updating: boolean;
}

/** A file the picker gave that was not added, by its name. */
export interface RefusedFile {
  name: string;
  reason: RefusalCode;
}

/** The picker's files: the new documents' ids, and those refused. Both empty when cancelled. */
export interface AddDocumentsReply {
  added: string[];
  refused: RefusedFile[];
}

/** A document being read: its pages (or slides) read while Reading, then, once Ready, its passages
 *  understood for search; "done" when understanding is over, whole or not (the engine down). */
export interface DocumentProgress {
  id: string;
  stage: "reading" | "understanding" | "done";
  done: number;
  total: number;
}

// --- The voices (evra.services.voices) ---

/** Where a talk starts: the Assistant's General or My meetings. */
export type TalkStart = "general" | "meetings";

/** Everything about the voices, as `voice_state` gives it and `voice.state` sends it, whole. */
export interface VoiceState {
  /** The engine and every voice are on this PC. */
  ready: boolean;
  /** The voice chosen, by id. */
  voice: string;
  starts_in: TalkStart;
  voices: { id: string; name: string }[];
  /** What is still to download, in MB (10^6 bytes); 0 once ready. */
  download_mb: number;
  download: {
    state: "idle" | "running" | "stopping" | "failed";
    /** Bytes. */
    done: number;
    total: number;
    /** Only when failed. */
    reason: "" | "offline" | "disk" | "checksum" | "error";
  };
  /** The voice heard now, from the press on, so also while its sample is being made; "" for none. */
  playing: string;
  /** Whom the engine and the voices are by, a sentence each. */
  credits: string[];
}

/** `voice.failed`: a sample couldn't be heard. It comes after the state that ends it. */
export interface VoiceFailed {
  reason: "no_speaker" | "error";
}

export interface VoiceReply {
  ok: boolean;
  /** "recording": the microphone is in use; "not_saved": applied, but not written to disk. */
  reason?: "busy" | "closing" | "unknown" | "not_ready" | "recording" | "not_saved" | "invalid";
}

// --- Talk (evra.services.talk): a hands-free conversation in a chat, one at a time ---

export type TalkPhase = "opening" | "listening" | "thinking" | "speaking" | "ended";
export type TalkEnding = "owner" | "silence" | "recording" | "mic" | "model" | "recogniser" | "closing";

/** How the talk goes, as `talk_state` gives it and `talk.state` sends it on every change. */
export interface TalkState {
  state: TalkPhase;
  /** "" for a new chat until it listens, and with no talk since the app started. */
  chat_id: string;
  /** The microphone in use, by name; "" until it is open. */
  mic: string;
  /** Why it ended; "" until then. */
  ended: TalkEnding | "";
  /** What went wrong in the latest turn: nothing to play the voice on, the voice itself, or words
   *  that were not made out. */
  problem: "" | "no_speaker" | "voice" | "not_caught";
  /** Where Evra looks things up for the answer under way; false when it doesn't. */
  searching: false | "web" | "meetings";
  /** The switch: where the next answer comes from. */
  mode: ChatMode;
  /** Since the microphone opened. */
  seconds: number;
}

/** `talk.turn`: a question stored with its answer still to come; sent again as the question grows. */
export interface TalkTurn {
  chat_id: string;
  question: ChatMessage;
  answer: ChatMessage;
}

/** Why a talk did not start. "ended": the owner ended it before it had opened. */
export type TalkRefusal = AssistantRefusal | "no_model" | "no_voice" | "no_speech_model" | "mic" | "recogniser" | "ended";

export interface TalkReply {
  ok: boolean;
  /** Only when ok: the chat it is in, new when none was given. */
  chat?: ChatSummary;
  reason?: TalkRefusal;
  busy_chat?: { id: string; title: string };
  /** Only for "mic", as `start_recording` gives them. */
  error?: string;
  hint?: string;
}

export interface EvraApi {
  ping(message: string): Promise<PingReply>;
  app_info(): Promise<AppInfo>;
  request_hello(): Promise<null>;
  list_meetings(): Promise<MeetingSummary[]>;
  get_meeting(meetingId: string): Promise<MeetingDetail | null>;
  list_mics(): Promise<MicList>;
  start_recording(micName: string): Promise<StartReply>;
  stop_recording(): Promise<OkReply>;
  write_note(meetingId: string): Promise<OkReply>;
  /** The note of a saved chat with a talk in it, written or written again. */
  write_chat_note(chatId: string): Promise<OkReply & { meeting_id?: string }>;
  ask_meeting(meetingId: string, question: string): Promise<AskReply>;
  /** Reads the meeting into the model ahead of a question; the reply says nothing useful. */
  prepare_ask(meetingId: string): Promise<OkReply>;
  rename_meeting(meetingId: string, title: string): Promise<OkReply>;
  /** Saved, it is followed by `promises.changed`. */
  set_item_status(itemId: string, status: ItemStatus): Promise<OkReply>;
  /** Take back what a turn did to a task. Followed by `promises.changed`, as the next is. */
  undo_task(taskId: string): Promise<OkReply>;
  /** Set a task's reminder from the owner's words; "unreadable" when they hold no time. */
  remind_of_task(taskId: string, words: string): Promise<{ ok: boolean; reason?: string }>;
  /** Read again on `promises.changed`: a status, a new note or who a 1:1 was with changed. */
  list_promises(): Promise<PromiseLists>;
  /** The meeting's whole pad, as it is now; Python refuses all of it if any line is bad. */
  save_notes(
    meetingId: string,
    lines: { id: string; text: string; captured_at: number | null; pasted: boolean }[],
  ): Promise<OkReply>;
  recording_state(): Promise<RecordingState>;
  /** Who a 1:1 was with, by name (found whatever its case, else made); null or "" for no one. */
  set_meeting_person(meetingId: string, name: string | null): Promise<WithReply>;
  /** Everyone the owner has named, by name. */
  list_people(): Promise<PersonSummary[]>;
  rename_person(personId: string, name: string): Promise<NameReply>;
  /** Remove a person from all meetings: they say "Them" again. */
  remove_person(personId: string): Promise<OkReply>;
  /** Every chat, kept or not, the one changed last first. */
  list_chats(): Promise<ChatSummary[]>;
  /** A chat as it is now, an answer being written included; null for no such chat. */
  open_chat(chatId: string): Promise<OpenChat | null>;
  /** {} when Python has no Assistant (tests): no starters. */
  assistant_starters(): Promise<Starters | Record<string, never>>;
  /** Ask in a chat, or in a new one (`chatId` null, kept unless `save` is false). */
  ask_assistant(
    chatId: string | null,
    mode: ChatMode,
    text: string,
    save: boolean,
    preset: Preset | null,
    personId: string | null,
  ): Promise<AssistantReply>;
  /** Refused "unknown" once the answer is no longer being written. */
  stop_reply(messageId: string): Promise<AssistantOk>;
  /** The chat's last General answer, written again in its place. */
  regenerate(messageId: string, steer: Steer): Promise<AssistantReply>;
  /** An answer's choice or chip, by its place there, asked as a new question worded `label`. */
  choose(messageId: string, what: "choice" | "chip", index: number, label: string): Promise<AssistantReply>;
  rename_chat(chatId: string, title: string): Promise<AssistantOk>;
  /** For good, a reply running in it stopped first (Python waits up to 2 s for it). */
  delete_chat(chatId: string): Promise<AssistantOk>;
  continue_chat(chatId: string): Promise<ContinueReply>;
  /** Warms the model for the mode as the page opens; the reply says nothing useful. */
  prepare_assistant(mode: ChatMode): Promise<OkReply>;
  /** Start the owner's Ollama if it isn't running, and wait until it answers. */
  start_ollama(): Promise<OllamaStartReply>;
  /** The page turned dark (or light): the window's title bar takes its colours. */
  set_title_bar(dark: boolean): Promise<OkReply>;
  get_settings(): Promise<SettingsInfo>;
  set_theme(theme: Theme): Promise<OkReply>;
  set_note_model(model: string): Promise<OkReply>;
  list_note_models(): Promise<NoteModels>;
  open_data_folder(): Promise<OkReply>;
  /** A source's link, in the default browser; only http:// and https:// are opened. */
  open_link(url: string): Promise<OkReply>;
  /** Whether setup is behind the owner, the run in progress, and the last look at the PC. */
  setup_state(): Promise<SetupState>;
  /** Looks at the PC and suggests a setup. Downloads nothing. */
  check_setup(): Promise<CheckSetupReply>;
  /** Downloads and checks a setup; progress comes as `setup.state` and `setup.progress`. */
  start_setup(profile: string): Promise<SetupStartReply>;
  stop_setup(): Promise<OkReply>;
  /** Set up later: the app opens; notes wait until the owner sets them up in Settings. */
  skip_setup(): Promise<OkReply>;
  /** What Evra calls the owner; "" for no name. */
  set_owner_name(name: string): Promise<OwnerNameReply>;
  set_web_answers(on: boolean): Promise<OkReply>;
  set_reminder_time(clock: string): Promise<OkReply>;
  set_in_tray(on: boolean): Promise<OkReply>;
  set_with_windows(on: boolean): Promise<OkReply>;
  /** The name Windows has for the owner, for the welcome's name box to start from. */
  guess_owner_name(): Promise<OwnerNameGuess>;
  /** The microphone the next recording uses, by name ("" = Windows default), as the rail keeps it. */
  choose_mic(micName: string): Promise<OkReply>;
  /** The welcome card's mic check: `mic.level` events ({level: 0..1}) until stop_mic_check.
   *  Nothing is recorded. */
  check_mic(micName: string): Promise<MicCheckReply>;
  stop_mic_check(): Promise<OkReply>;
  /** Windows' microphone privacy page, where a blocked microphone is allowed again. */
  open_mic_settings(): Promise<OkReply>;
  /** Every document, newest first. */
  list_documents(): Promise<DocumentInfo[]>;
  /** Opens Windows' file picker and adds what is chosen; followed by `documents.updated`. */
  add_documents(): Promise<AddDocumentsReply>;
  /** For good; a document being read stops first. Followed by `documents.updated`. */
  remove_document(documentId: string): Promise<OkReply>;
  /** Evra's copy, in the program Windows uses for its type. */
  open_document(documentId: string): Promise<OkReply>;
  /** Null when Python has no voices (tests). */
  voice_state(): Promise<VoiceState | null>;
  /** Fetches what is missing; its progress comes as `voice.state`. */
  download_voices(): Promise<VoiceReply>;
  /** What was fetched stays for the next download. */
  stop_voice_download(): Promise<VoiceReply>;
  /** Plays a voice's sample, instead of the one playing. It doesn't choose the voice. */
  play_voice(voiceId: string): Promise<VoiceReply>;
  /** Answers once it is silent. */
  stop_voice(): Promise<VoiceReply>;
  set_voice(voiceId: string): Promise<VoiceReply>;
  set_talk_starts_in(where: TalkStart): Promise<VoiceReply>;
  /** Turns the microphone on, in a chat or a new one (`chatId` null, kept unless `save` is false),
   *  on the side the owner picked by hand (`mode`) or the one in Settings (null).
   *  Answers once it listens, or with why not. Only ever called for the owner's press on Talk. */
  talk_start(chatId: string | null, save: boolean, mode: ChatMode | null): Promise<TalkReply>;
  /** Moves the switch of the talk under way. */
  talk_mode(mode: ChatMode): Promise<AssistantOk>;
  /** Typed instead of spoken: one more turn, answered aloud. */
  talk_say(text: string): Promise<AssistantOk>;
  /** Cuts the answer off, and listens again. */
  talk_skip(): Promise<AssistantOk>;
  talk_end(): Promise<AssistantOk>;
  /** The last `talk.state`; null when Python has no Talk (tests). */
  talk_state(): Promise<TalkState | null>;
}

type Handler = (payload: unknown) => void;

declare global {
  interface Window {
    pywebview?: { api: EvraApi };
    __evraEmit?: (name: string, payload: unknown) => void;
  }
}

const handlers = new Map<string, Set<Handler>>();
let apiOverride: EvraApi | null = null;

export function setApiForTests(api: EvraApi | null): void {
  apiOverride = api;
}

// pywebview injects `window.pywebview = { api: {} }` first and fills in the methods later
// (then fires `pywebviewready`), so an api object alone does not mean it is usable.
function readyApi(): EvraApi | null {
  const api = window.pywebview?.api;
  return api && typeof api.app_info === "function" ? api : null;
}

export function getApi(timeoutMs = 10_000): Promise<EvraApi> {
  if (apiOverride) return Promise.resolve(apiOverride);
  const ready = readyApi();
  if (ready) return Promise.resolve(ready);
  return new Promise((resolve, reject) => {
    const onReady = () => {
      window.clearTimeout(timer);
      const api = readyApi();
      if (api) resolve(api);
      else reject(new Error("pywebviewready fired without an api"));
    };
    const timer = window.setTimeout(() => {
      window.removeEventListener("pywebviewready", onReady);
      reject(new Error("Python bridge not available"));
    }, timeoutMs);
    window.addEventListener("pywebviewready", onReady, { once: true });
  });
}

export function onEvent(name: string, handler: Handler): () => void {
  const set = handlers.get(name) ?? new Set<Handler>();
  handlers.set(name, set);
  set.add(handler);
  return () => {
    set.delete(handler);
  };
}

export function emit(name: string, payload: unknown): void {
  handlers.get(name)?.forEach((handler) => handler(payload));
}

window.__evraEmit = emit;
