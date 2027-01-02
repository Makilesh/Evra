import { Fragment, useEffect, useState, type ReactNode } from "react";
import { getApi, type AnswerPoint, type AskFailureReason, type ChatMessage, type ChatMode, type Chip, type Choice, type CitedPassage, type ItemStatus, type Steer, type WebSource } from "@/bridge";
import { copyText } from "@/clipboard";
import { AlertIcon, CheckIcon, ChevronIcon, CopyIcon, RegenerateIcon } from "@/components/icons";
import { Line, ListRows, META, MeetingRow, TimeTab } from "@/components/ListRows";
import { MeetingLink } from "@/components/PromiseSections";
import { TaskRows } from "@/components/TaskRows";
import { dateRange, dayLabel, meetingLine, passagePlace } from "@/format";
import { cn } from "@/lib/utils";
import { Markdown } from "@/markdown";
import { askFailureText, canAskAgain, strings } from "@/strings";
import { isFinal } from "@/useAssistant";
import type { ShownPromises } from "@/usePeople";
import type { OwnerOllama } from "@/useOwnerOllama";

/** What the rows need from the page: the promises, the meetings, and what asks in the chat. */
export interface AnswerActions {
  /** An answer is being written in the chat: whatever else asks in it waits. */
  writing: boolean;
  /** A talk runs: an answer can't be written again meanwhile, so nothing offers it. */
  talking?: boolean;
  /** The window's one list of promises; null until listed. */
  promises: ShownPromises | null;
  promisesUnread: boolean;
  onStatus: (id: string, status: ItemStatus) => void;
  onOpenMeeting: (meetingId: string, utteranceId?: string) => void;
  /** Open the chat a task was said in. */
  onOpenChat?: (chatId: string) => void;
  /** Asks a question again in a mode: Ask in General, Ask My meetings instead, Ask again. */
  onAsk: (text: string, mode: ChatMode) => void;
  onChoose: (messageId: string, what: "choice" | "chip", index: number, label: string) => void;
  onRegenerate: (messageId: string, steer: Steer) => void;
  /** The owner's Ollama, when Evra can start it: an answer that failed because it isn't running
   *  offers to start it. */
  ollama?: OwnerOllama | null;
  now: () => number;
}

/** The thread's band buttons (starters, chips, choices, offers), drawn as the Ask tab's
 *  one-click questions; while an answer is written, at half strength with muted words. */
export const BAND_BUTTON =
  "rounded-lg bg-band px-3 py-1.5 text-[13px] leading-5 font-semibold transition-colors enabled:hover:bg-band-deep disabled:cursor-not-allowed disabled:bg-band/50 disabled:text-muted";
const SMALL_PRIMARY =
  "rounded-lg bg-ink px-3 py-1 font-semibold whitespace-nowrap text-pad transition-colors enabled:hover:bg-ink/88 disabled:cursor-not-allowed disabled:bg-ink/40";
const QUIET =
  "inline-flex h-8 items-center gap-1.5 rounded-lg px-1.5 text-[13px] leading-5 font-semibold text-muted transition-colors enabled:hover:bg-band enabled:hover:text-ink disabled:cursor-not-allowed";

/** What an answer read: notes, the lines of meetings (a detail), or documents' passages alone. An
 *  answer with no coverage yet goes by its kind (ruling C4). */
type Source = "notes" | "lines" | "passages";
const sourceOf = (m: ChatMessage): Source => m.coverage?.source ?? (m.kind === "detail" ? "lines" : "notes");

type Stages = ChatMessage["stages"];

interface AnswerRowsProps {
  message: ChatMessage;
  /** The question it answers: asked again, in General or My meetings, by its offers. */
  question: ChatMessage | null;
  /** The chat's last General answer: it can be written again. */
  last: boolean;
  actions: AnswerActions;
}

/** The fill an answer's block takes: its question's band while it is written or when it ended
 *  without rows, points or text (band-deep for a failure); none once it settles onto the pad. */
type Fill = "band" | "deep" | null;

// An answer's rows in one block that stays as the answer changes, so the band leaves a settling
// answer with the row's 140ms fill change (index.css). A joined block (`data-joined`) holds its
// question's band as one: index.css squares the corners where they meet.
export function AnswerRows(props: AnswerRowsProps) {
  const { fill, rows } = answerRows(props);
  return (
    <div
      data-joined={fill ? "" : undefined}
      className={cn("answer-fill rounded-b-[8px]", fill === "band" && "bg-band", fill === "deep" && "bg-band-deep")}
    >
      {rows}
      {props.message.tasks.length > 0 && <TaskRows tasks={props.message.tasks} now={props.actions.now} />}
    </div>
  );
}

/** An answer's rows by its state and kind, with the fill its block takes. */
function answerRows({ message, question, last, actions }: AnswerRowsProps): { fill: Fill; rows: ReactNode } {
  const source = sourceOf(message);
  if (!isFinal(message)) return { fill: "band", rows: <Live message={message} source={source} /> };
  const steps = { stages: message.stages, source };
  const ended = (props: EndedProps) => ({ fill: props.deep ? ("deep" as const) : ("band" as const), rows: <Ended {...props} /> });
  const settled = (rows: ReactNode) => ({ fill: null, rows });
  const toGeneral = message.offer === "general" && question && (
    <button type="button" disabled={actions.writing} onClick={() => actions.onAsk(question.text, "general")} className={SMALL_PRIMARY}>
      {strings.askInGeneral}
    </button>
  );
  switch (message.state) {
    case "failed": {
      const reason = (message.reason ?? undefined) as AskFailureReason | undefined;
      const { ollama } = actions;
      if (reason === "ollama_down" && ollama && question) {
        // start the owner's Ollama, then ask again once it answers
        const starting = ollama.state === "starting";
        const start = (
          <>
            <button
              type="button"
              disabled={actions.writing || starting}
              onClick={() => void ollama.start().then((ok) => ok && actions.onAsk(question.text, question.mode))}
              className={SMALL_PRIMARY}
            >
              {starting ? strings.startingOllama : strings.startOllama}
            </button>
            {ollama.state === "failed" && <p className={cn(META, "mt-1.5 text-ink/80")}>{strings.ollamaDidNotStart}</p>}
          </>
        );
        return ended({ deep: true, title: strings.notAnswered, text: askFailureText(reason), ...steps, action: start });
      }
      const again = canAskAgain(reason) && question && (
        <button type="button" disabled={actions.writing} onClick={() => actions.onAsk(question.text, question.mode)} className={SMALL_PRIMARY}>
          {strings.askAgain}
        </button>
      );
      return ended({ deep: true, title: strings.notAnswered, text: askFailureText(reason), ...steps, action: again });
    }
    case "removed":
      return ended({ text: strings.answerRemoved, stages: [], source });
    case "not_found":
      return ended({ text: searched(message, actions.now()), ...steps, action: toGeneral });
    case "unchecked": // no point held
      return ended({
        text: message.dropped > 0 ? strings.pointsRemoved(message.dropped, source) : searched(message, actions.now()),
        ...steps,
      });
    case "stopped":
      if (message.mode === "general" && message.text) break; // it keeps its text
      return ended({ text: stoppedText(message), ...steps });
  }
  if (message.state === "skipped") return ended({ text: strings.talkSkipped, ...steps }); // before any sound
  if (message.kind === "reminded") return settled(<Line className="pt-3 pb-0.5 whitespace-pre-line">{message.text}</Line>);
  if (message.mode === "general") return settled(<General message={message} question={question} last={last} actions={actions} />);
  if (message.spoken) return settled(<Looked message={message} source={source} actions={actions} />);
  switch (message.kind) {
    case "decline":
      return ended({ text: message.reason === "mood" ? strings.declineMood : strings.declinePerformance, ...steps });
    case "general": // My meetings' "This isn't in your meetings"
      return ended({ text: strings.notInMeetings, ...steps, action: toGeneral });
    case "ask_back":
      return settled(<AskBack message={message} actions={actions} />);
    case "list":
      return settled(<Lists message={message} actions={actions} />);
    default: // a topic, a detail or a catch-up
      return settled(<Points message={message} source={source} actions={actions} />);
  }
}

/** What a talk found in My meetings: the words said, then the rows or the points under them. */
function Looked({ message, source, actions }: { message: ChatMessage; source: Source; actions: AnswerActions }) {
  return (
    <>
      <Line className="pt-3 pb-0.5">{message.text}</Line>
      {message.points.length > 0 && <Points message={message} source={source} actions={actions} />}
      {message.lists.length > 0 && <Lists message={message} actions={actions} />}
      {message.choices.length > 0 && <AskBack message={message} actions={actions} />}
      {message.state === "cut" && <CutShort text={strings.talkCut} />}
    </>
  );
}

/** What was searched, with nothing found on it. */
function searched(m: ChatMessage, now: number): string {
  const c = m.coverage;
  return c ? strings.notFound(c.searched, dateRange(c.from, c.to, now), c.source, c.documents) : strings.notInMeetings;
}

const stoppedText = (m: ChatMessage) => (m.reason === "recording" ? strings.stoppedRecording : strings.stopped);

/** An answer being written, in its question's band: the stage it is on beside the progress rule
 *  ("Loading the model…" passes and is never a step), or a General answer's label, then its text
 *  as it arrives. */
function Live({ message, source }: { message: ChatMessage; source: Source }) {
  const general = message.mode === "general";
  const stage = message.stage;
  const count = stage === null ? null : (message.stages.findLast((s) => s.stage === stage)?.count ?? null);
  return (
    <div className="sheet-row">
      <div className="sheet-point pt-0 pb-3">
        {general && !message.spoken && ( // a talk may be looking in the meetings
          <p className={META}>{message.stages.some((s) => s.stage === "searching") ? strings.generalWebLabel : strings.generalLabel}</p>
        )}
        {general && message.text && message.said !== undefined ? (
          <Said text={message.text} said={message.said} />
        ) : general && message.text ? (
          <div className="pt-1">
            <Markdown text={message.text} />
          </div>
        ) : (
          <p className={cn(META, "min-h-5")}>{stage === null ? "" : strings.assistantStage(stage, count, source)}</p>
        )}
      </div>
      <span aria-hidden="true" className="sheet-mid progress-mid">
        <span />
      </span>
    </div>
  );
}

/** An answer being said, whole as written so far: what has not begun to sound is muted. */
function Said({ text, said }: { text: string; said: number }) {
  const rest = text.slice(said);
  return (
    <p className="pt-1 whitespace-pre-line [overflow-wrap:anywhere]">
      {text.slice(0, said)}
      {rest && <span className="text-muted">{rest}</span>}
    </p>
  );
}

interface EndedProps {
  text: string;
  stages: Stages;
  source: Source;
  /** Its one action, under the sentence. */
  action?: ReactNode;
  title?: string;
  /** A failure: band-deep, with its own 11px above. */
  deep?: boolean;
}

/** An answer that ended without one, joined under its question's band: the sentence, any steps
 *  under it, and its one action under them; the far side stays empty, as a General answer's. */
function Ended({ text, stages, source, action, title, deep = false }: EndedProps) {
  const [open, setOpen] = useState(false);
  const record = stepsRecord(stages, source);
  const ink = deep && "text-ink/80"; // muted is too faint on band-deep
  return (
    <div className="sheet-row">
      <div className={cn("sheet-point pb-3", deep ? "pt-[11px]" : "pt-0.5")}>
        {title && <p className="caps text-[15px] leading-[18px] text-rule-ink">{title}</p>}
        <p className={cn(title && "mt-1.5")}>{text}</p>
        {record && (
          <p className={cn(META, "mt-0.5", ink)}>
            <StepsToggle open={open} onToggle={() => setOpen((shown) => !shown)} />
          </p>
        )}
        {record && open && <p className={cn(META, ink)}>{record}</p>}
        {action && <div className="mt-2.5">{action}</div>}
      </div>
      <span className="sheet-mid on-rule" />
    </div>
  );
}

/** What an answer did, as one line: "Planning · Reading 3 notes · Checking 4 points". None when it
 *  holds no step but writing; loading never enters it. */
function stepsRecord(stages: Stages, source: Source): string | null {
  const kept = stages.filter((s) => s.stage !== "loading");
  if (!kept.some((s) => s.stage !== "writing")) return null;
  return kept.map((s) => strings.assistantStage(s.stage, s.count, source)).join(" · ");
}

/** "Steps" with its chevron, folded each time the chat opens. */
function StepsToggle({ open, onToggle }: { open: boolean; onToggle: () => void }) {
  return (
    <button
      type="button"
      aria-expanded={open}
      onClick={onToggle}
      className="inline-flex items-center gap-0.5 rounded-sm underline decoration-transparent underline-offset-[3px] hover:text-ink hover:decoration-rule"
    >
      {strings.steps}
      <ChevronIcon width={12} height={12} className={cn("motion-safe:transition-transform", open && "rotate-180")} />
    </button>
  );
}

/** The 13px line that leads an answer 12px under its question (a count, the coverage, General's
 *  label), with Steps after it and, open, the record under it. */
function Lead({ text, stages, source }: { text: string; stages: Stages; source: Source }) {
  const [open, setOpen] = useState(false);
  const record = stepsRecord(stages, source);
  return (
    <>
      <Line className={cn(META, "flex flex-wrap items-baseline gap-x-3 pt-3 pb-0.5")}>
        <span>{text}</span>
        {record && <StepsToggle open={open} onToggle={() => setOpen((shown) => !shown)} />}
      </Line>
      {record && open && <Line className={cn(META, "pt-0 pb-0.5")}>{record}</Line>}
    </>
  );
}

/** Under what an answer said before it was stopped or cut off. */
function CutShort({ text }: { text: string }) {
  return (
    <div className="sheet-row mt-2 bg-band">
      <p className="sheet-point pt-[11px] pb-3">{text}</p>
      <span className="sheet-mid on-rule" />
    </div>
  );
}

/** A General answer: its label, its text in Evra's Markdown (the far side stays empty), and the
 *  quiet buttons under it; the chat's last can be written again, shorter or with more detail. */
function General({ message, question, last, actions }: AnswerRowsProps) {
  const again: [Steer, string, ReactNode][] = [
    ["again", strings.regenerate, <RegenerateIcon key="icon" />],
    ["shorter", strings.shorter, null],
    ["longer", strings.longer, null],
  ];
  return (
    <>
      <Lead text={message.sources.length > 0 ? strings.generalWebLabel : strings.generalLabel} stages={message.stages} source="notes" />
      <Line className="pt-1">
        <Markdown text={message.text} />
      </Line>
      {message.sources.length > 0 && <SourceList sources={message.sources} />}
      {message.searches.length > 0 && <Line className={cn(META, "pt-1")}>{strings.searchedFor(message.searches)}</Line>}
      {message.state === "answered" && message.reason === "cut_off" && <Line className={cn(META, "pt-1")}>{strings.cutOff}</Line>}
      {message.state === "answered" && message.reason === "web_failed" && <Line className={cn(META, "pt-1")}>{strings.webFailed}</Line>}
      {message.skipped.map((link) => (
        <Line key={link.site + link.why} className={cn(META, "pt-1")}>
          {strings.skippedLink(link.site, link.why)}
        </Line>
      ))}
      {(message.state === "stopped" || message.state === "cut") && (
        <CutShort text={message.state === "cut" ? strings.talkCut : stoppedText(message)} />
      )}
      {message.offer === "meetings" && question && (
        <Line className="pt-2 pb-0.5">
          <button
            type="button"
            disabled={actions.writing}
            // asked once in General with /general: My meetings gets the question itself
            onClick={() => actions.onAsk(question.text.replace(/^\/general\s+/i, ""), "meetings")}
            className={BAND_BUTTON}
          >
            {strings.askMyMeetings}
          </button>
        </Line>
      )}
      <Line className="flex flex-wrap items-center gap-0.5 pt-1 pb-0.5">
        <CopyAnswer text={message.text} />
        {last &&
          again.map(([steer, label, icon]) => (
            <button key={steer} type="button" disabled={actions.writing} onClick={() => actions.onRegenerate(message.id, steer)} className={QUIET}>
              {icon}
              {label}
            </button>
          ))}
      </Line>
    </>
  );
}

/** "1. Title — site, date": what a source button reads. */
const sourceLabel = (s: WebSource) => `${s.n}. ${s.title} — ${s.site}${s.date ? `, ${s.date}` : ""}`;

/** The web sources an answer drew on, numbered as its [n] citations are; one opens in the browser. */
function SourceList({ sources }: { sources: WebSource[] }) {
  return (
    <Line className="pt-2">
      <p className={META}>{strings.sources}</p>
      <ul className="mt-0.5">
        {sources.map((s) => (
          <li key={s.n}>
            <button
              type="button"
              onClick={() => void getApi().then((api) => api.open_link(s.url)).catch(() => {})}
              className="rounded-sm text-left text-[13px] leading-5 underline decoration-rule underline-offset-[3px] hover:decoration-2"
            >
              {sourceLabel(s)}
            </button>
          </li>
        ))}
      </ul>
      {sources.some((s) => s.tool === "weather") && <p className={META}>{strings.weatherCredit}</p>}
    </Line>
  );
}

/** Copy, as Copied with a check (or why not) for two seconds; the row starts at its text's edge. */
function CopyAnswer({ text }: { text: string }) {
  const [result, setResult] = useState<"idle" | "copied" | "failed">("idle");
  useEffect(() => {
    if (result === "idle") return;
    const timer = window.setTimeout(() => setResult("idle"), 2000);
    return () => window.clearTimeout(timer);
  }, [result]);
  return (
    <button
      type="button"
      onClick={() => void copyText(text).then((ok) => setResult(ok ? "copied" : "failed"))}
      className={cn(QUIET, "-ml-1.5")}
    >
      {result === "copied" ? <CheckIcon /> : result === "failed" ? <AlertIcon /> : <CopyIcon />}
      <span aria-live="polite">{result === "copied" ? strings.copied : result === "failed" ? strings.copyFailed : strings.copy}</span>
    </button>
  );
}

function choiceLabel(choice: Choice): string {
  if (choice.kind === "person") return choice.name;
  if (choice.kind === "meeting") return choice.title;
  return { this_week: strings.thisWeek, last_week: strings.lastWeek, this_month: strings.thisMonth }[choice.when];
}

/** One question back, on the pad, with its choices: people or dates as band buttons, meetings as
 *  meeting rows. A choice runs at once; with nothing to choose, the owner types the answer. */
function AskBack({ message, actions }: { message: ChatMessage; actions: AnswerActions }) {
  const asked = { who: strings.askWho, when: strings.askWhen, which_meeting: strings.askWhich }[message.ask ?? "who"];
  const pick = (index: number, label: string) => () => actions.onChoose(message.id, "choice", index, label);
  const { choices } = message;
  return (
    <>
      {/* a talk has said it */}
      {!message.spoken && <Line className="pt-3 pb-0.5">{asked}</Line>}
      {choices.length === 0 ? (
        <Line className={cn(META, "pt-0 pb-0.5")}>{strings.typeTheAnswer}</Line>
      ) : choices.some((choice) => choice.kind === "meeting") ? (
        <ul className="pt-2">
          {choices.map(
            (choice, n) =>
              choice.kind === "meeting" && (
                <MeetingRow
                  key={choice.meeting_id}
                  title={choice.title}
                  line={meetingLine({ started_at: choice.started_at, duration_ms: null }, actions.now())}
                  disabled={actions.writing}
                  onOpen={pick(n, choice.title)}
                />
              ),
          )}
        </ul>
      ) : (
        <Line className="flex flex-wrap gap-2 pt-2 pb-1">
          {choices.map((choice, n) => (
            <button key={n} type="button" disabled={actions.writing} onClick={pick(n, choiceLabel(choice))} className={BAND_BUTTON}>
              {choiceLabel(choice)}
            </button>
          ))}
        </Line>
      )}
    </>
  );
}

const CHIPS = { only_overdue: strings.chipOnlyOverdue, theirs_only: strings.chipTheirsOnly, mine_only: strings.chipMineOnly };
const chipLabel = (chip: Chip) => (chip.chip === "catch_up" ? strings.catchUpOn(chip.name) : CHIPS[chip.chip]);

/** The follow-ups an answer offers, 12px under it, 8px apart. */
function Chips({ message, actions }: { message: ChatMessage; actions: AnswerActions }) {
  if (message.chips.length === 0) return null;
  return (
    <Line className="flex flex-wrap gap-2 pt-3 pb-1">
      {message.chips.map((chip, n) => (
        <button
          key={n}
          type="button"
          disabled={actions.writing}
          onClick={() => actions.onChoose(message.id, "chip", n, chipLabel(chip))}
          className={BAND_BUTTON}
        >
          {chipLabel(chip)}
        </button>
      ))}
    </Line>
  );
}

/** A list answer is the rows themselves, each list under its own count line. */
function Lists({ message, actions }: { message: ChatMessage; actions: AnswerActions }) {
  return (
    <>
      {message.lists.map((list, n) => (
        <Fragment key={n}>
          <Lead
            text={strings.countLine(list.what, list.count, list.meetings, dateRange(list.from, list.to, actions.now()), list)}
            stages={n === 0 ? message.stages : []}
            source="notes"
          />
          <ListRows list={list} actions={actions} />
        </Fragment>
      ))}
      <Chips message={message} actions={actions} />
    </>
  );
}

/** A topic, detail or catch-up: its coverage line, then its checked points, and how many the
 *  check removed. */
function Points({ message, source, actions }: { message: ChatMessage; source: Source; actions: AnswerActions }) {
  const c = message.coverage; // a reply cut short has none, and promises none
  return (
    <>
      {c && (
        <Lead
          text={strings.coverage(c.searched, dateRange(c.from, c.to, actions.now()), c.read, c.source, c.documents)}
          stages={message.stages}
          source={source}
        />
      )}
      <ul>
        {message.points.map((point, n) => (
          <Point key={n} point={point} actions={actions} />
        ))}
      </ul>
      {message.dropped > 0 && <Line className={cn(META, "pt-2.5 pb-0.5")}>{strings.pointsRemoved(message.dropped, source)}</Line>}
      <Chips message={message} actions={actions} />
    </>
  );
}

/** A point: a detail's has its lines' time tabs on the rule and the lines on the far side; a topic's
 *  or a catch-up's has its meetings there as stacked links. The passages it cites follow. */
function Point({ point, actions }: { point: AnswerPoint; actions: AnswerActions }) {
  const { onOpenMeeting, now } = actions;
  const lines = point.lines.filter((line, n) => point.lines.findIndex((l) => l.utterance_id === line.utterance_id) === n);
  return (
    <li className="group/row sheet-row point-row">
      <p className="sheet-point">{point.text}</p>
      <span className="sheet-mid on-rule">
        {lines.map((line) => (
          <TimeTab key={line.utterance_id} ms={line.start_ms} onOpen={() => onOpenMeeting(line.meeting_id, line.utterance_id)} />
        ))}
      </span>
      <div className="sheet-quotes">
        {lines.length > 0 ? (
          lines.map((line) => (
            <p key={line.utterance_id} className="quote">
              <span className={cn("caps mr-1.5 text-[14px]", line.speaker === strings.you ? "text-you" : "text-them")}>
                {line.speaker}
              </span>
              <q>{line.text}</q>
            </p>
          ))
        ) : (
          <div className="flex flex-col items-start gap-1">
            {point.meetings.map((meeting) => (
              <MeetingLink
                key={meeting.id}
                label={`${meeting.title} · ${dayLabel(meeting.started_at, now())}`}
                onOpen={() => onOpenMeeting(meeting.id)}
              />
            ))}
          </div>
        )}
        {point.passages && point.passages.length > 0 && (
          <div className="mt-1 flex flex-col items-start gap-1">
            {point.passages.map((passage) => (
              <Passage key={passage.chunk_id} passage={passage} />
            ))}
          </div>
        )}
      </div>
    </li>
  );
}

/** A cited passage's chip: pressed, it shows the passage under it, as a detail shows its lines,
 *  with its file to open; pressed again, it closes. A removed document's says only that. */
function Passage({ passage }: { passage: CitedPassage }) {
  const [open, setOpen] = useState(false);
  const [notOpened, setNotOpened] = useState(false);
  if (passage.removed) return <span className="text-[13px] leading-5 text-muted">{strings.removedDocument}</span>;
  const openFile = async () => {
    setNotOpened(false);
    try {
      setNotOpened(!(await (await getApi()).open_document(passage.document_id)).ok);
    } catch {
      setNotOpened(true);
    }
  };
  return (
    <>
      <MeetingLink
        label={`${passage.name} · ${passagePlace(passage)}`}
        expanded={open}
        onOpen={() => setOpen((shown) => !shown)}
      />
      {open && (
        <>
          {/* whole, not cut at a line's four: it was asked for */}
          <p className="quote line-clamp-none whitespace-pre-line">
            <q>{passage.text}</q>
          </p>
          <MeetingLink label={strings.openFile} onOpen={() => void openFile()} />
          {notOpened && <p className={META}>{strings.documentNotOpened}</p>}
        </>
      )}
    </>
  );
}
