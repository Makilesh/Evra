// Every user-facing string in one place (BUILD.md §8.4: one i18n layer later).
// The product's name is read at build from src/evra/constants.py (vite.config.ts).
import type {
  AnswerList,
  AskFailureReason,
  AskRefusal,
  AssistantRefusal,
  DocumentInfo,
  EngineKind,
  NoteFailureReason,
  RefusalCode,
  SetupFailure,
  SetupRefusal,
  SetupStepKind,
  Stage,
  TalkEnding,
  TalkRefusal,
  TalkState,
  Theme,
  VoiceState,
} from "@/bridge";

const APP = __APP_NAME__;

const STAGES: Record<string, string> = {
  linking: "Linking your notes…",
  writing: "Writing note…",
  items: "Listing action items…",
  combining: "Putting the note together…",
};

/** A count and its noun, which agrees with it: "1 note", "3 notes". */
const SKIP_REASONS: Record<string, string> = {
  blocked: "it points inside this PC or network",
  not_text: "it isn't a web page or plain text",
  http: "the site returned an error",
  too_big: "it's too large",
  bad_reply: "its reply couldn't be read",
  offline: "couldn't connect",
  timeout: "it didn't answer in time",
};
const skipReason = (why: string) => SKIP_REASONS[why] ?? "something went wrong reading it";

const counted = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

/** What an Assistant answer read: meetings' notes, their lines (a detail), or documents' passages
 *  alone. */
type Source = "notes" | "lines" | "passages";

/** "9 meetings", or "9 meetings and 2 documents" when documents were searched too. */
const searchedCount = (meetings: number, documents: number) =>
  `${counted(meetings, "meeting")}${documents > 0 ? ` and ${counted(documents, "document")}` : ""}`;

const DOCUMENT_TYPES: Record<DocumentInfo["ext"], string> = {
  pdf: "PDF",
  docx: "Word",
  pptx: "PowerPoint",
  md: "Markdown",
  txt: "Text",
};

/** "120 pages", "14 slides": a PowerPoint file counts slides. */
const pagesOf = (n: number, ext: DocumentInfo["ext"]) => counted(n, ext === "pptx" ? "slide" : "page");

/** Why a document couldn't be read, after "Couldn't read: ". */
const DOCUMENT_FAILURES: Record<string, string> = {
  no_text: "there's no text in it to read",
  locked: "it's protected by a password",
  damaged: "the file may be damaged",
};

/** Why a file was not added, one plain line each. */
const DOCUMENT_REFUSALS: Record<RefusalCode, (name: string) => string> = {
  wrong_type: (name) => `${name} isn't a file ${APP} can read. Add a PDF, Word, PowerPoint, Markdown or text file.`,
  too_big: (name) => `${name} is over 50 MB.`,
  too_many_pages: (name) => `${name} has more than 2,000 pages.`,
  locked: (name) => `${name} is protected by a password.`,
  damaged: (name) => `${name} couldn't be opened. It may be damaged.`,
  duplicate: (name) => `${name} is already in your documents.`,
  full: (name) => `${name} wasn't added: ${APP} keeps up to 200 documents. Remove one first.`,
};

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
    case "searching":
      return count === null ? "Looking it up" : `Looking up ${counted(count, "source")}`;
    case "reading":
      // no meeting read: the answer rests on documents alone
      if (source === "passages" || count === 0) return "Reading documents";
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
  /** The claim while Web answers is on: the search words leave, the meetings never do. */
  claimWeb: "Your meetings stay on this PC",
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
  tomorrow: "Tomorrow",
  noMeetings: "No meetings yet.",
  noMatches: "No meetings match.",
  liveNow: "Recording",
  selectMeeting: "Select a meeting, or press Record to start one.",
  welcomeTitle: "Press Record when the call starts.",
  welcomeTitleNamed: (name: string) => `${name}, press Record when the call starts.`,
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
  /** A rail row's meta: who the 1:1 was with, and a meeting that has no note. */
  rowWith: (name: string) => `with ${name}`,
  rowNoNote: "No note",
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
  noteGaps: "Part of this note is missing",
  /** The stamp's count of the points the check took out of a note (unsupported, or too unsure). */
  noteRemoved: (n: number) => `${n} ${n === 1 ? "point" : "points"} removed by the check`,
  /** A recording the app closing cut short (a crash, a forced close): kept as far as it got. */
  cutShort: (at: string) => `This recording stopped at ${at}, when ${APP} closed. Its transcript up to then is kept.`,
  listMissing: (title: string) => `${APP} couldn't list the ${title.toLowerCase()}.`,
  partMissing: (from: string, to: string) => `${APP} couldn't read ${from}–${to} of the call, so the note leaves it out.`,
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
  noNoteNoModel: "No note: no AI model is set up, so meetings keep only their transcript.",
  askNoModel: "Asking needs an AI model, and none is set up.",
  assistantNoModel: "The Assistant needs an AI model, and none is set up.",
  promisesNoModel: "Promises come from notes, and with no AI model set up, meetings get no note.",
  writeNote: "Write note",
  // --- The note of a talk, from its chat ---
  writeTalkNote: "Write the note",
  openTalkNote: "Open the note",
  updateTalkNote: "Update the note",
  talkNoteRefused: "The note can't be written right now. Try again once nothing is being recorded or written.",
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
  // --- A task said in a chat, under its turn ---
  taskAdded: "Added to Promises",
  taskChanged: "Changed in Promises",
  /** "by Friday" and "on Friday" read on; "Friday" too. */
  taskDue: (due: string) => `Due ${due}`,
  reminderAt: (when: string) => `Reminder ${when}`,
  taskOutsideChat: "Kept though this chat is not saved",
  change: "Change",
  changeReminder: (task: string) => `Change the reminder: ${task}`,
  undoTask: (task: string) => `Undo: ${task}`,
  whenToRemind: "When should I remind you?",
  whenExample: "tomorrow at 9",
  setReminder: "Set",
  /** On a row that a clicked notification opened. */
  remindAgain: "Remind me again",
  inAnHour: "in an hour",
  tomorrowMorning: "tomorrow",
  timeUnreadable: "I couldn't read a time in that. Try “tomorrow at 9” or “Friday at 15:00”.",
  taskNotChanged: "That couldn't be changed. Try again.",
  /** The Set aside section's toggle, and its name for screen readers. */
  showSetAside: (n: number) => `Show ${n}`,
  showSetAsideLabel: (n: number) => `Show ${n} set aside`,
  hideSetAside: "Hide",
  hideSetAsideLabel: "Hide set aside",
  putBack: "Put back",
  putBackLabel: (text: string) => `Put back: ${text}`,
  noPromises: "No open promises. Action items from your 1:1s and your chats show up here until you tick them done.",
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
  startOllama: "Start Ollama",
  startingOllama: "Starting Ollama…",
  ollamaDidNotStart: "Ollama didn't start. Start it from the system tray, then try again.",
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
  yourName: "Your name",
  yourNameHelp: `What ${APP} calls you. It stays on this PC.`,
  ownNameNotSaved: `${APP} couldn't save your name. Try again.`,
  noteModel: "Note model",
  noteModelHelp: "The model in Ollama that writes each note, on this PC.",
  recommended: (model: string) => `${model} (recommended)`,
  findingModels: "Looking for models in Ollama…",
  ollamaQuiet: "Ollama isn't answering, so its models can't be listed. Start Ollama, then check again.",
  engineQuiet: `${APP}'s AI engine isn't answering, so its models can't be listed. Check again in a moment.`,
  modelNotDownloaded: (model: string) => `${model} isn't downloaded. Set up AI models to get it.`,
  checkAgain: "Check again",
  modelMissing: (model: string) => `${model} isn't installed in Ollama. Run:`,
  pullCommand: (model: string) => `ollama pull ${model}`,
  webAnswers: "Web answers",
  webAnswersHelp:
    "General can look things up on Wikipedia, Open-Meteo (weather) and Frankfurter (exchange rates), and read links you paste. Only the search words leave this PC, never your meetings.",
  switchOn: "On",
  switchOff: "Off",
  reminders: "Reminders",
  remindersHelp: "Of the tasks you mention in a chat. Each comes once, and waits while you record or talk.",
  reminderTime: "With a day but no time, remind me at",
  keepInTray: `Keep ${APP} by the clock when I close it, while a reminder waits`,
  startWithWindows: `Start ${APP} by the clock when I sign in to Windows`,
  talk: "Talk",
  talkHelp: `${APP}'s voice, for talking with it. The voices run on this PC.`,
  voicesMissing: "The voices aren't downloaded yet.",
  downloadVoices: (size: string) => `Download voices (${size})`,
  /** The voices' download, for screen readers. */
  voicesProgress: "Voices download",
  voicesFailures: {
    offline: "Couldn't reach the download. Check your internet connection.",
    disk: "Not enough disk space for the voices.",
    checksum: "The download was damaged. Try again.",
    error: "The download stopped unexpectedly. Try again.",
  } as Record<Exclude<VoiceState["download"]["reason"], "">, string>,
  /** Read out as the download gets there; a failure is read out by its own line. */
  voicesPhases: {
    idle: "Download stopped.",
    running: "Downloading the voices.",
    stopping: "",
    failed: "",
    ready: "The voices are ready.",
  } as Record<VoiceState["download"]["state"] | "ready", string>,
  voice: "Voice",
  play: "Play",
  playVoice: (name: string) => `Play ${name}`,
  stopVoice: (name: string) => `Stop ${name}`,
  voiceProblems: {
    no_speaker: "Couldn't play the voice. Check your speaker in Windows.",
    recording: "You can hear a voice once the recording or talk ends.",
    error: "Couldn't play the voice. Try again.",
  },
  talkStartsIn: "Talk starts in",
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
  /** The label of a General answer that looked things up. */
  generalWebLabel: "General · from the web, not your meetings",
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
  coverage: (searched: number, range: string, read: number, source: Source, documents = 0) => {
    if (source === "passages") return `Searched ${counted(documents, "document")}`;
    const what = source === "lines" ? `read lines from ${counted(read, "meeting")}` : `read ${counted(read, "note")}`;
    return `Searched ${searchedCount(searched, documents)} · ${range} · ${what}`;
  },
  allDates: "all dates",
  notFound: (searched: number, range: string, source: Source = "notes", documents = 0) =>
    source === "passages"
      ? `Searched ${counted(documents, "document")}: nothing on this.`
      : `Searched ${searchedCount(searched, documents)}, ${range}: nothing on this.`,
  removedDocument: "Removed document",
  openFile: "Open file",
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
  /** Under a General answer stored as `answered` with the reason `web_failed`. */
  webFailed: "Couldn't reach the web, so this answer is from the model's own knowledge.",
  /** Under a General answer, one line per pasted link that could not be read. */
  skippedLink: (site: string, why: string) => `Couldn't read ${site || "a link"}: ${skipReason(why)}.`,
  sources: "Sources",
  searchedFor: (searches: { tool: string; text: string }[]) => `Searched for: ${searches.map(searchText).join(" · ")}`,
  /** Open-Meteo's licence (CC BY 4.0) asks for this beside weather. */
  weatherCredit: "Weather data by Open-Meteo.com",
  webAnswersOffHint: "Web answers are off. Turn them on in Settings.",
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
    `${counted(n, "point")} removed: ${
      source === "lines" ? "not in what was said" : source === "passages" ? "not in the documents" : "not in the notes"
    }`,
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
  // --- Talk, in the box's place (DESIGN.md, Talk) ---
  talkOpening: "Starting…",
  talkWords: {
    opening: "Starting",
    listening: "Listening",
    thinking: "Thinking",
    speaking: "Speaking",
  } as Record<Exclude<TalkState["state"], "ended">, string>,
  talkSearching: { web: "Searching the web", meetings: "Looking in your meetings" },
  talkEndingWord: "Ending",
  talkMicOpening: "Turning the microphone on",
  talkMicOn: (mic: string) => (mic ? `Microphone on: ${mic}` : "Microphone on"),
  talkMicStillOn: "Microphone still on: keep talking if you weren't done",
  talkMicIgnored: `Microphone ignored while ${APP} speaks`,
  talkMicClosing: "Turning the microphone off",
  talkProblems: {
    no_speaker: `${APP} couldn't speak, so its answer is only shown. Check your speaker in Windows.`,
    voice: `${APP} couldn't speak, so its answer is only shown.`,
    not_caught: `${APP} didn't catch that. Say it again, or type it.`,
  } as Record<Exclude<TalkState["problem"], "">, string>,
  /** On the strip's My meetings, in Settings, and as a line when the box was on it. */
  typeInstead: "Type instead",
  typeInsteadPlaceholder: "Type instead…",
  talkNotSent: "That wasn't sent. Press Enter to try again.",
  /** A talk that was left and still runs, over whatever else is open. */
  talkStill: (title: string) => `Still talking in "${title}"`,
  endTalk: "End talk",
  endingTalk: "Ending…",
  skip: "Skip",
  stopSpeaking: "Stop speaking",
  escKey: "Esc",
  talkNeedsVoice: `${APP} needs its voice first.`,
  notNow: "Not now",
  talkEnded: {
    owner: "Talk ended.",
    silence: "Talk ended: nothing was said for two minutes.",
    recording: "Talk ended: a recording started.",
    mic: "Talk ended: the microphone went away.",
    model: "Talk ended: the AI model stopped answering.",
    recogniser: "Talk ended: speech recognition didn't start. Press Talk to try again.",
    closing: "Talk ended.",
  } as Record<TalkEnding, string>,
  /** An answer the owner cut off while it was said, or before any of it was. */
  talkCut: "Cut off",
  talkSkipped: "Skipped",
  /** The / picker: step one's commands, each with its line. */
  commands: "Commands",
  commandLines: [
    ["/promises", "Your open promises, both ways"],
    ["/week", "This week's decisions, promises and open questions"],
    ["/catchup", "Catch me up on someone"],
    ["/general", "Ask once in General"],
  ] as const,
  // --- Settings: the AI models row ---
  aiModels: "AI models",
  aiModelsHelp: `What writes your notes and answers. It runs on this PC, so nothing leaves it.`,
  aiEngine: (kind: EngineKind) => (kind === "managed" ? `${APP}'s own AI engine` : "Ollama on this PC"),
  aiNotSetUp: "Not set up yet: recordings are transcribed, but no notes are written.",
  aiTranscriptsOnly: "Transcripts only: no AI model is set up.",
  aiSetupRunning: (name: string) => `Setting up ${name}…`,
  aiSetupNamed: (name: string, model: string) => `${name} · ${model}`,
  changeSetup: "Change setup",
  setUpAi: "Set up AI models",
  showSetup: "Show setup",
  // --- First-run setup (DESIGN.md, Setup) ---
  setupTitle: `Set up ${APP}`,
  setupLead: `${APP} writes notes with an AI model that runs on this PC, so your meetings never leave it. Choose how much to download.`,
  setupThisPc: "This PC",
  setupChoose: "Choose a setup",
  setupEngineHead: "AI engine",
  checkingPc: "Looking at this PC…",
  checkFailed: `${APP} couldn't look at this PC.`,
  checkFailedHint: "Try again. Nothing was downloaded.",
  tryAgain: "Try again",
  setupNames: {
    best: "Best",
    light: "Light",
    transcripts: "Transcripts only",
  } as Record<string, string>,
  /** What each setup gives, before where it runs: the trade-off in the owner's words. */
  setupBlurbs: {
    best: "The larger model, with the most reliable answers about your meetings.",
    light: "A smaller model: notes close to Best's, but less reliable answers.",
  } as Record<string, string>,
  transcriptsWhere: "Record and read transcripts on this PC. No AI notes or answers until you add a model.",
  noEngineHere: `${APP} can't run AI models on this kind of PC yet.`,
  needsDisk: (size: string) => `Needs ${size} free on the disk.`,
  suggested: "Suggested",
  downloads: (size: string) => `Downloads ${size}`,
  nothingToDownload: "Already on this PC",
  engineManaged: (size: string) =>
    size ? `${APP} installs its own copy of the Ollama AI engine (${size}), used only by ${APP}.` : `${APP} uses its own copy of the Ollama AI engine, already installed.`,
  engineExternal: (version: string) => `${APP} uses the Ollama already on this PC (version ${version}).`,
  engineStopped: "Ollama is installed here but isn't running. Start it and check again to use it instead.",
  engineOld: (version: string) => `The Ollama on this PC (${version}) is older than ${APP} needs, so ${APP} installs its own copy.`,
  setUpChoice: (name: string) => `Set up ${name}`,
  setUpLater: "Set up later",
  setupClose: "Close setup",
  setupFinePrint: "The models come from the Ollama library and the engine from Ollama's own release. Every file is checked before use.",
  /** First run's rail: the app's name, then where setup has got to. */
  appName: APP,
  setupJourneyLabel: "Setup",
  /** No break inside "GPU · 12 GB" (no-break spaces): a long card name wraps before its last word. */
  pcCard: (name: string, size: string) =>
    `${name.replace(/ (?=\S+$)/, "\u00a0")}\u00a0·\u00a0${size.replace(" ", "\u00a0")}`,
  pcNoCard: "No graphics card for AI",
  pcMemory: (size: string) => `${size} memory`,
  pcFree: (size: string) => `${size} free on disk`,
  /** The fit: how much of this PC's graphics memory (or memory) a setup needs. */
  gaugeCard: "Graphics memory",
  gaugeMemory: "Memory",
  /** Under the fit: how long a note takes where the setup runs, or why it can't run here. */
  setupSpeed: {
    gpu: "A note in a minute or two.",
    cpu: "On the processor, a long call's note can take 15 minutes or more.",
  },
  tooMuch: (have: string) => `This PC has ${have} GB.`,
  noCardHere: "This PC has no graphics card for AI.",
  oldProcessor: "This PC's processor is too old to run it.",
  gaugeOf: (need: string, have: string) => `${need} of ${have} GB`,
  gaugeOver: (need: string) => `Needs ${need} GB`,
  noAiModel: "No AI model",
  suggestedHere: "Suggested for this PC",
  setUpHere: "Set up on this PC",
  stampWhere: {
    gpu: "On the graphics card",
    partial: "Partly on the graphics card",
    cpu: "On the processor",
  } as Record<string, string>,
  stepPurposes: {
    speech: "Turns what's said into text, on this PC.",
    engine: `Runs the AI models on this PC, only for ${APP}.`,
    note_model: "Writes each meeting's note and answers your questions.",
    embedding_model: "Finds the meetings that answer a question.",
    check: "Makes sure each model runs on this PC.",
  } as Record<SetupStepKind, string>,
  setupProgress: "All downloads",
  setupParts: "What setup downloads and checks",
  /** A step's state, read out after its name: its mark shows it. */
  stepStates: { waiting: "not started", active: "in progress", done: "done", failed: "failed" } as Record<string, string>,
  percent: (n: number) => `${n}%`,
  stopKeeps: "Stopping keeps what's downloaded.",
  settingUp: (name: string) => `Setting up ${name}`,
  stepNames: {
    speech: "Speech models",
    engine: "AI engine",
    note_model: "Note model",
    embedding_model: "Search model",
    check: "Check it works",
  } as Record<SetupStepKind, string>,
  stepStages: { unpacking: "Unpacking…", checking: "Checking the files…" } as Record<string, string>,
  checkStepHint: "Loading the models. The first time can take a minute.",
  bytesOf: (done: string, total: string) => `${done} of ${total}`,
  perSecond: (size: string) => `${size}/s`,
  timeLeft: (seconds: number) => (seconds < 60 ? "under a minute left" : `about ${Math.round(seconds / 60)} min left`),
  stopSetup: "Stop",
  stoppingSetup: "Stopping…",
  setupDone: `${APP} is ready`,
  setupDoneNamed: (name: string) => `${APP} is ready, ${name}`,
  /** Under the done stamp (which says where the model runs): what that means for each note. */
  setupDoneWhere: {
    gpu: "Each meeting's note is ready a minute or two after it ends.",
    partial: "Part of the model runs on the processor, so each note takes a little longer.",
    cpu: "The model runs on the processor, so each note takes several minutes.",
  } as Record<string, string>,
  setupDoneTranscripts: `Recordings are transcribed on this PC. You can add AI notes later in Settings.`,
  lighterOffer: (name: string) => `${name} would write notes faster on this PC.`,
  switchTo: (name: string) => `Switch to ${name}`,
  startUsing: `Start using ${APP}`,
  setupFinished: "Done",
  setupStopped: "Setup paused.",
  setupStoppedHint: "What's downloaded is kept, so it carries on from there.",
  resume: "Resume",
  chooseAnother: "Choose another setup",
  setupFailures: {
    network: "The download stopped because the connection dropped. Check the internet connection and try again; finished parts are kept.",
    disk: "The disk is full, so setup stopped. Free up some space and try again.",
    not_found: "A model couldn't be found in the Ollama library. Try again later, or choose another setup.",
    engine: `The AI engine didn't start on this PC. Try again; if it keeps failing, choose Transcripts only for now.`,
    damaged: "A downloaded file didn't match its checksum, so it wasn't kept. Try again to download it afresh.",
    check: "The models downloaded but didn't pass the check. Try again, or choose a lighter setup.",
    busy: `${APP} is recording or writing a note. Set up once it's finished.`,
    error: "Setup stopped unexpectedly. Try again.",
  } as Record<SetupFailure, string>,
  setupRefusals: {
    busy: `${APP} is recording or writing a note. Set up once it's finished.`,
    running: "Setup is already running.",
    unknown: "That setup isn't offered on this PC. Check again.",
    disk: "There isn't enough free disk space for that setup. Free up space, or choose a lighter setup.",
    invalid: "That setup isn't offered on this PC. Choose another setup.",
  } as Record<SetupRefusal, string>,
  // --- The welcome card (DESIGN.md, Welcome card): first run, over the app ---
  welcomeLabel: `Welcome to ${APP}`,
  coverLead: `${APP} writes the notes for your calls. Before the first one:`,
  coverSteps: [`Tell ${APP} your name`, "Check your microphone", "Set up the AI that writes your notes"],
  getStarted: "Get started",
  welcomeJourney: [
    "Your name",
    "Your microphone",
    "Look at this PC",
    "Choose a setup",
    "Download",
    "Check it works",
    "Ready to record",
  ],
  nameTitle: `What should ${APP} call you?`,
  namePlaceholder: "Your name",
  nameHelp: "It stays on this PC. You can change it in Settings.",
  nameFromWindows: "This is your name in Windows. Keep it or change it: it stays on this PC.",
  continueOn: "Continue",
  back: "Back",
  micTitle: `Can ${APP} hear you?`,
  micLead: "Say a few words, as you would on a call. Nothing is recorded.",
  micLevel: "Microphone level",
  micHeard: `${APP} hears you.`,
  micQuiet: `${APP} hasn't heard anything yet.`,
  micQuietHint: "If you're speaking, check the microphone isn't muted, or choose another one. Windows may also be keeping desktop apps from it.",
  micCantOpen: `${APP} couldn't open this microphone.`,
  micCantOpenHint: "Choose another one, or check that Windows lets desktop apps use the microphone.",
  openMicSettings: "Open microphone settings",
  // --- The Documents page ---
  documents: "Documents",
  documentsShortcut: "Ctrl D",
  addFiles: "Add files",
  documentsEmpty:
    "Add documents for the Assistant to search alongside your meetings: PDF, Word, PowerPoint, Markdown or text files.",
  /** A row's meta line: its type, its pages or slides (none for Word, Markdown, text), when added. */
  documentType: (ext: DocumentInfo["ext"]) => DOCUMENT_TYPES[ext],
  documentPages: (n: number, ext: DocumentInfo["ext"]) => pagesOf(n, ext),
  addedOn: (day: string) => `Added ${day}`,
  documentWaiting: "Waiting",
  documentReading: "Reading",
  documentReadingAt: (done: number, total: number, ext: DocumentInfo["ext"]) =>
    `Reading · ${ext === "pptx" ? "slide" : "page"} ${done} of ${total}`,
  documentUnderstanding: (percent: number) => `Understanding ${percent}%`,
  documentReady: "Ready",
  documentReadySkipped: (n: number, ext: DocumentInfo["ext"]) => `Ready, ${pagesOf(n, ext)} skipped`,
  documentFailed: (reason: string | null) => `Couldn't read: ${DOCUMENT_FAILURES[reason ?? ""] ?? DOCUMENT_FAILURES.damaged}`,
  documentWordsOnly: "Search by words only until the AI engine runs",
  documentUpdating: "Updating for the new AI model",
  openDocument: "Open",
  openDocumentLabel: (name: string) => `Open ${name}`,
  removeDocument: "Remove",
  removeDocumentLabel: (name: string) => `Remove ${name}`,
  removed: "Removed",
  documentNotOpened: `${APP} couldn't open it. Windows may have no program for this type of file.`,
  documentRefused: (name: string, reason: RefusalCode) => DOCUMENT_REFUSALS[reason](name),
};

/** A download size in plain units: "740 MB", "9.9 GB", "120 GB" (decimal, as models are published). */
export function size(mb: number): string {
  if (mb >= 100_000) return `${Math.round(mb / 1000)} GB`;
  return mb >= 1000 ? `${(mb / 1000).toFixed(1)} GB` : `${Math.max(1, Math.round(mb))} MB`;
}

/** Bytes in the same units; "0 MB" only for none at all. */
export function sizeOfBytes(bytes: number): string {
  return bytes === 0 ? "0 MB" : size(bytes / 1_000_000);
}

let engineKind: EngineKind = "external";

/** Which engine the failure texts speak of: the owner's Ollama, or the app's own (get_settings). */
export function setEngineKind(kind: EngineKind): void {
  engineKind = kind;
}

export function noteFailureText(reason: NoteFailureReason, model?: string): string {
  switch (reason) {
    case "engine_down":
      return `${APP}'s AI engine isn't set up, or didn't start. Set up AI models in Settings, then try again.`;
    case "ollama_down":
      return engineKind === "managed"
        ? `${APP}'s AI engine stopped. Try again to start it.`
        : "Ollama isn't running. Start it from the system tray (or install it from ollama.com).";
    case "model_missing":
      return engineKind === "managed"
        ? "The note model isn't downloaded. Set up AI models in Settings."
        : `The note model isn't installed. Run: ollama pull ${model ?? ""}`.trim();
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
      return engineKind === "managed"
        ? "The note model isn't downloaded. Set up AI models in Settings."
        : "The note model isn't installed in Ollama. Choose another in Settings, or install it with ollama pull.";
    case "engine_down":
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

/** One web search, in words: news and weather searches are only a topic or a place. */
function searchText({ tool, text }: { tool: string; text: string }): string {
  if (tool === "weather") return `weather in ${text}`;
  if (tool === "news") return text === "headlines" ? "news headlines" : `news on ${text}`;
  return text;
}

/** The word for how a talk goes. */
export function talkWord({ state, searching }: Pick<TalkState, "state" | "searching">, ending: boolean): string {
  if (searching && !ending) return strings.talkSearching[searching];
  return ending || state === "ended" ? strings.talkEndingWord : strings.talkWords[state];
}

/** What a screen reader hears of a talk: the word, and what went wrong; never its levels. */
export function talkStateText(talk: Pick<TalkState, "state" | "problem" | "searching">, ending: boolean): string {
  const word = talkWord(talk, ending);
  return talk.problem && !ending ? `${word}. ${strings.talkProblems[talk.problem]}` : word;
}

/** Why a talk didn't start. "no_voice" has the download in the box's place, and "mic" Windows' own
 *  words; "ended" was the owner's wish, so there is nothing to say. */
export function talkRefusalText(reason: TalkRefusal | undefined, busyChat?: { title: string }): string {
  switch (reason) {
    case "busy":
      return busyChat ? strings.assistantBusy(busyChat.title) : `${APP} is busy with something else. Try again in a moment.`;
    case "recording":
      return "You can talk once the recording ends.";
    case "note":
      return "You can talk once the note is written.";
    case "unknown":
      return strings.assistantUnknown;
    case "no_model":
      return strings.assistantNoModel;
    case "no_speech_model":
      return `${APP} can't hear you yet: its speech models aren't downloaded. Get them with Change setup in Settings.`;
    case "recogniser":
      return "The talk couldn't start: speech recognition didn't load. Try again.";
    default:
      return "The talk couldn't start. Try again.";
  }
}
