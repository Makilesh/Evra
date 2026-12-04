// Every user-facing string in one place (BUILD.md §8.4: one i18n layer later).
// The product's name is read at build from src/evra/constants.py (vite.config.ts).
import type {
  AnswerList,
  AskFailureReason,
  AskRefusal,
  AssistantRefusal,
  NoteFailureReason,
  Stage,
  Theme,
} from "@/bridge";

const APP = __APP_NAME__;

const STAGES: Record<string, string> = {
  linking: "Linking your notes…",
  writing: "Writing note…",
  items: "Listing action items…",
  combining: "Putting the note together…",
};

/** A count and its noun, which agrees with it: "1 note", "3 notes". */
const counted = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** What an Assistant answer read: meetings' notes, or their lines (a detail). */
type Source = "notes" | "lines";

/** What a list answer counts, one and many. */
const LISTED: Record<AnswerList["what"], [string, string]> = {
  promises: ["open promise", "open promises"],
  decisions: ["decision", "decisions"],
  open_questions: ["open question", "open questions"],
  meetings: ["meeting", "meetings"],
};

/** A step of an Assistant answer, with its count when it has one (DESIGN.md, Assistant). Loading
 *  is a passing line, never kept as a step. */
function assistantStage(stage: Stage, count: number | null, source: Source): string {
  switch (stage) {
    case "loading":
      return strings.loadingModel;
    case "folding":
      return "Folding earlier turns";
    case "planning":
      return "Planning";
    case "reading":
      if (count === null) return "Reading notes";
      return source === "lines" ? `Reading lines from ${counted(count, "meeting")}` : `Reading ${counted(count, "note")}`;
    case "checking":
      return count === null ? "Checking points" : `Checking ${counted(count, "point")}`;
    case "writing":
      return "Writing";
  }
}

export const strings = {
  claim: "Everything stays on this PC",
  record: "Record",
  stop: "Stop",
  loading: "Loading…",
  stopping: "Stopping…",
  writingNote: "Writing note…",
  microphone: "Microphone",
  windowsDefault: (name: string) => (name ? `Windows default (${name})` : "Windows default"),
  notConnected: (name: string) => `${name} (not connected)`,
  recordingTime: "Recording time",
  you: "You",
  them: "Them",
  meetings: "Meetings",
  searchMeetings: "Search meetings",
  searchShortcut: "Ctrl K",
  today: "Today",
  yesterday: "Yesterday",
  noMeetings: "No meetings yet.",
  noMatches: "No meetings match.",
  liveNow: "Recording",
  selectMeeting: "Select a meeting, or press Record to start one.",
  welcomeTitle: "Press Record when the call starts.",
  welcomeSteps: [
    "You and Them are transcribed live, on this PC.",
    "When you stop, the note is written here once, complete.",
    "Every point sits beside the words it came from.",
  ],
  shortcuts: "Shortcuts",
  searchShortcutHelp: "Search your meetings",
  meetingTabs: "Meeting",
  noteTab: "Note",
  transcriptTab: "Transcript",
  lineCount: (n: number) => `${n} ${n === 1 ? "line" : "lines"}`,
  oneOnOne: "1:1",
  withPerson: (name: string) => `1:1 with ${name}`,
  addWith: "Add who it was with",
  withLabel: "Who the 1:1 was with",
  nameTaken: "Someone else already has that name.",
  nameReserved: `${APP} shows you as “You”. Pick another name.`,
  nameEmpty: "Type a name, or press Escape to keep the old one.",
  nameNotSaved: "Couldn't save that name. Try again, or press Escape to keep the old one.",
  renameMeeting: "Rename meeting",
  meetingTitle: "Meeting title",
  captureNotes: "Capture notes",
  whereFrom: "Where it came from",
  noteNotWritten: "Note not written",
  writtenHere: "Written on this PC",
  pointsChecked: (n: number) => `${n} ${n === 1 ? "point" : "points"} checked against the transcript`,
  copyMarkdown: "Copy as Markdown",
  /** A code block's own Copy, in an Assistant answer. */
  copy: "Copy",
  copied: "Copied",
  copyFailed: "Couldn't copy",
  noTranscript: "Nothing has been transcribed yet.",
  listening: "Listening…",
  noNote: "No note yet.",
  writeNote: "Write note",
  writingNoteDetail: "The note is being written on this PC. It appears here once, complete.",
  retry: "Retry",
  dismiss: "Dismiss",
  jumpTo: (clock: string) => `Jump to ${clock} in the transcript`,
  markDone: (text: string) => `Done: ${text}`,
  promises: "Promises",
  /** After "Promises" in the rail, for screen readers: the number shown is how many are open. */
  openCount: (n: number) => `${n} open`,
  openPromises: "Open promises",
  youPromised: "You promised",
  theyPromised: "They promised",
  done: "Done",
  notAPromise: "Not a promise",
  /** A row set aside, within its Undo time; and the Promises page's section of them. */
  setAside: "Set aside",
  undo: "Undo",
  /** The Set aside section's toggle, and its name for screen readers. */
  showSetAside: (n: number) => `Show ${n}`,
  showSetAsideLabel: (n: number) => `Show ${n} set aside`,
  hideSetAside: "Hide",
  hideSetAsideLabel: "Hide set aside",
  putBack: "Put back",
  putBackLabel: (text: string) => `Put back: ${text}`,
  noPromises: "No open promises. Action items from your 1:1s show up here until you tick them done.",
  promisesUnread: `${APP} couldn't read your promises. Open the page again to try once more.`,
  renameEverywhere: (name: string) => `Rename ${name} everywhere`,
  removeFromAll: (name: string) => `Remove ${name} from all meetings`,
  removeConfirm: (name: string) => `Remove ${name} from all meetings? They will show as Them again.`,
  removeYes: "Remove",
  removeNo: "Keep",
  removeFailed: `${APP} couldn't remove them. Try again.`,
  fromYourNotes: "From your notes",
  notesTab: "My notes",
  notesPlaceholder: "Type a note. Each line is stamped with the time you wrote it.",
  noteLine: (n: number) => `Note line ${n}`,
  notesSaveFailed: `Couldn't save your notes. They stay here; ${APP} tries again as you type.`,
  /** What the note's progress band says; "part:2:6" is the second of a long call's six parts. */
  stages: (stage: string): string | undefined => {
    const part = /^part:(\d+):(\d+)$/.exec(stage);
    return part ? `Reading part ${part[1]} of ${part[2]}…` : STAGES[stage];
  },
  askTab: "Ask",
  askLabel: "Ask about this meeting",
  askPlaceholder: "Ask about this meeting…",
  askButton: "Ask",
  askIntro: "Ask anything about this call. Every answer sits beside the lines it came from.",
  askSuggestions: ["What did I promise?", "What did they promise?", "What did we decide?", "What's still open?"],
  askThinking: "Reading the meeting…",
  notDiscussed: "Not discussed in this meeting.",
  askUnchecked: `${APP} found an answer but couldn't check it against the transcript, so it isn't shown.`,
  askExcerpt: `This call is too long to read whole, so ${APP} read the parts that match your question.`,
  askExcerptNothing: `This call is too long to read whole. ${APP} looked only at the parts that match your question.`,
  askAgain: "Ask again",
  askAnswered: "Answer ready",
  askAfterRecording: "You can ask once the recording ends.",
  askAfterNote: "You can ask once the note is written.",
  bridgeDown: `${APP} couldn't reach its Python side. Close the window and start ${APP} again.`,
  settings: "Settings",
  settingsShortcut: "Ctrl ,",
  closeSettings: "Close settings",
  closeHint: "Close (Esc)",
  theme: "Theme",
  themeNames: { light: "Light", dark: "Dark", system: "Match Windows" } as Record<Theme, string>,
  themeHelp: "Match Windows follows your Windows light or dark mode.",
  noteModel: "Note model",
  noteModelHelp: "The model in Ollama that writes each note, on this PC.",
  recommended: (model: string) => `${model} (recommended)`,
  findingModels: "Looking for models in Ollama…",
  ollamaQuiet: "Ollama isn't answering, so its models can't be listed. Start Ollama, then check again.",
  checkAgain: "Check again",
  modelMissing: (model: string) => `${model} isn't installed in Ollama. Run:`,
  pullCommand: (model: string) => `ollama pull ${model}`,
  meetingsFolder: "Meetings folder",
  meetingsFolderHelp: "Your meetings are kept here, and only here.",
  openFolder: "Open folder",
  folderNotOpened: "Couldn't open the folder.",
  about: "About",
  aboutHelp: "No accounts and no analytics: your meetings never leave this PC.",
  appVersion: (name: string, version: string) => `${name} ${version}`,
  settingNotSaved: `Couldn't save that change. It applies until ${APP} closes.`,
  // --- The Assistant page (DESIGN.md, Assistant) ---
  assistant: "Assistant",
  assistantShortcut: "Ctrl J",
  chats: "Chats",
  newChat: "New chat",
  closeChats: "Close chats",
  noChats: "No chats yet.",
  renameChat: "Rename chat",
  chatTitle: "Chat title",
  deleteChat: "Delete chat",
  deleted: "Deleted",
  myMeetings: "My meetings",
  general: "General",
  /** The switch between My meetings and General, for screen readers. */
  askIn: "Ask in",
  generalLabel: "General · not from your meetings or the web",
  assistantLabel: "Ask about your meetings, or anything",
  assistantPlaceholder: "Ask about your meetings, or anything…",
  send: "Send",
  regenerate: "Regenerate",
  shorter: "Shorter",
  longer: "More detail",
  dontSave: "Don't save this chat",
  notSaved: "Not saved",
  jumpToLatest: "Jump to latest",
  assistantBusy: (title: string) => `Wait for the answer in "${title}", or stop it.`,
  /** Busy with no chat to name: a question on a meeting's Ask tab holds the slot. */
  assistantBusyAsk: "Wait for the answer on the meeting's Ask tab, then ask again.",
  assistantRecording: "You can ask once the recording ends.",
  assistantNote: "You can ask once the note is written.",
  assistantInvalid: "Type a question of up to 2,000 characters.",
  assistantUnknown: "That chat is gone.",
  loadingModel: "Loading the model…",
  writing: "Writing…",
  answerReady: "Answer ready",
  assistantStage,
  steps: "Steps",
  coverage: (searched: number, range: string, read: number, source: Source) =>
    source === "lines"
      ? `Searched ${counted(searched, "meeting")} · ${range} · read lines from ${counted(read, "meeting")}`
      : `Searched ${counted(searched, "meeting")} · ${range} · read ${counted(read, "note")}`,
  allDates: "all dates",
  notFound: (searched: number, range: string) => `Searched ${counted(searched, "meeting")}, ${range}: nothing on this.`,
  askInGeneral: "Ask in General",
  askMyMeetings: "Ask My meetings instead",
  notInMeetings: "This isn't in your meetings.",
  /** A list's count line: "4 open promises from 3 meetings, 16–22 Nov", "No open promises, 16–22 Nov".
   *  A promise list of one side or overdue only says so: "13 overdue promises", "4 open promises of
   *  yours", "2 overdue promises to you". */
  countLine: (
    what: AnswerList["what"],
    n: number,
    meetings: number,
    range: string,
    only?: Pick<AnswerList, "side" | "overdue">,
  ) => {
    let [one, many] = LISTED[what];
    if (what === "promises" && only) {
      const whose = only.side === "you" ? " of yours" : only.side === "them" ? " to you" : "";
      const state = only.overdue ? "overdue" : "open";
      [one, many] = [`${state} promise${whose}`, `${state} promises${whose}`];
    }
    if (n === 0) return `No ${many}, ${range}`;
    const from = what === "meetings" ? "" : ` from ${counted(meetings, "meeting")}`;
    return `${counted(n, one, many)}${from}, ${range}`;
  },
  doneSince: (n: number) => `${n} done or set aside since`,
  /** Under a General answer stored as `answered` with the reason `cut_off`. */
  cutOff: "Cut off at the answer's length limit.",
  chipOnlyOverdue: "Only overdue",
  chipTheirsOnly: "Theirs only",
  chipMineOnly: "Mine only",
  catchUpOn: (name: string) => `Catch me up on ${name}`,
  askWho: "Who do you mean?",
  askWhen: "Which dates?",
  askWhich: "Which meeting?",
  /** Under an ask-back with nothing to choose. */
  typeTheAnswer: "Type the answer in the box below.",
  thisWeek: "This week",
  lastWeek: "Last week",
  thisMonth: "This month",
  declineMood: `${APP} doesn't guess how people felt. Ask what was said, and you'll get their words.`,
  declinePerformance: `${APP} doesn't build a case about a person from meetings.`,
  pointsRemoved: (n: number, source: Source) =>
    `${counted(n, "point")} removed: ${source === "lines" ? "not in what was said" : "not in the notes"}`,
  answerRemoved: "An answer that used a deleted meeting was removed",
  cpuSlow: "The model is partly on the CPU, so answers will be slow.",
  stopped: "Stopped",
  stoppedRecording: "Stopped: a recording started.",
  /** A failed answer's caps title. */
  notAnswered: "Not answered",
  meterText: `This chat is long, so ${APP} keeps a summary of its start.`,
  continueChat: "Start a new chat with a summary",
  starterPromised: "What did I promise this week?",
  starterOverdue: "What's overdue?",
  starterDecided: "What did we decide last week?",
  starterCatchUp: (name: string) => `Catch me up on ${name}`,
  starterOpenFromLast: (name: string) => `What's still open from my last 1:1 with ${name}?`,
  generalStarters: ["Draft a short agenda for a 1:1", "Explain something in plain words"],
  /** The / picker: step one's commands, each with its line. */
  commands: "Commands",
  commandLines: [
    ["/promises", "Your open promises, both ways"],
    ["/week", "This week's decisions, promises and open questions"],
    ["/catchup", "Catch me up on someone"],
    ["/general", "Ask once in General"],
  ] as const,
};

export function noteFailureText(reason: NoteFailureReason, model?: string): string {
  switch (reason) {
    case "ollama_down":
      return "Ollama isn't running. Start it from the system tray (or install it from ollama.com).";
    case "model_missing":
      return `The note model isn't installed. Run: ollama pull ${model ?? ""}`.trim();
    case "cloud_model":
      return `That model runs in Ollama's cloud. ${APP} only uses models on this PC: choose another note model in Settings.`;
    case "too_long":
      return "This meeting is too long for a note. You can still ask about it.";
    case "cut_off":
      return "The model ran out of room while writing.";
    case "invalid":
      return "The model didn't return a valid note.";
    case "nothing_supported":
      return "Nothing in the note could be checked against the transcript.";
    case "timeout":
      return "The model took too long.";
    case "no_transcript":
      return "Nothing was transcribed, so there's no note to write.";
    default:
      return "The note couldn't be written.";
  }
}

export function canRetry(reason: NoteFailureReason): boolean {
  return reason !== "too_long" && reason !== "no_transcript";
}

/** Asking the same question again can't help when it needs more room or there's no transcript.
 *  A cloud model can: the owner may pick another model in Settings first. */
export function canAskAgain(reason: AskFailureReason | undefined): boolean {
  return reason !== "too_long" && reason !== "no_transcript";
}

/** The note's failure texts in answer words; Ollama's own problems read the same for both. */
export function askFailureText(reason: AskFailureReason | undefined): string {
  switch (reason) {
    case "interrupted":
      return `${APP} closed before it answered. Ask again.`;
    case "too_long":
      return "This question needs more room than the model's settings allow.";
    case "cut_off":
      return "The model ran out of room while answering.";
    case "invalid":
      return "The model didn't return a valid answer.";
    case "timeout":
      return "The model took too long to answer.";
    case "nothing_supported":
      return "Nothing in the answer could be checked against the transcript.";
    case "no_transcript":
      return "Nothing was transcribed, so there's nothing to ask about.";
    case "model_missing":
      return "The note model isn't installed in Ollama. Choose another in Settings, or install it with ollama pull.";
    case "ollama_down":
    case "cloud_model":
      return noteFailureText(reason);
    default:
      return "The question couldn't be answered.";
  }
}

const ASK_REFUSALS: Record<AskRefusal, string> = {
  invalid: "Type a question of up to 500 characters.",
  busy: `${APP} is still answering another question.`,
  recording: strings.askAfterRecording,
  note: strings.askAfterNote,
  no_transcript: "There's no transcript to ask about yet.",
};

export function askRefusalText(reason: AskRefusal): string {
  return ASK_REFUSALS[reason];
}

/** Why the Assistant didn't take a question. Busy names the chat whose answer holds the slot;
 *  with none named, a question on a meeting's Ask tab holds it. */
export function assistantRefusalText(reason: AssistantRefusal, busyChat?: { title: string }): string {
  switch (reason) {
    case "busy":
      return busyChat ? strings.assistantBusy(busyChat.title) : strings.assistantBusyAsk;
    case "recording":
      return strings.assistantRecording;
    case "note":
      return strings.assistantNote;
    case "invalid":
      return strings.assistantInvalid;
    case "unknown":
      return strings.assistantUnknown;
  }
}
