import { useId, useRef, useState, type KeyboardEvent, type ReactNode, type RefObject } from "react";
import type { ChatMode, Preset, Starters } from "@/bridge";
import { BAND_BUTTON } from "@/components/AnswerRows";
import { CheckIcon } from "@/components/icons";
import { cn } from "@/lib/utils";
import { strings } from "@/strings";

/** A question, or a turn typed in a talk, holds up to this many characters (Python's MAX_TEXT). */
export const MAX_QUESTION = 2000;

const TALK =
  "h-10 shrink-0 rounded-lg bg-band px-4 font-semibold transition-colors [grid-area:talk] enabled:hover:bg-band-deep disabled:cursor-not-allowed disabled:bg-band/50 disabled:text-muted aria-disabled:cursor-default aria-disabled:text-muted";
const SEND =
  "h-10 shrink-0 rounded-lg bg-ink px-4 font-semibold text-pad transition-colors [grid-area:send] enabled:hover:bg-ink/88 disabled:cursor-not-allowed disabled:bg-ink/40";

/** What a question carries besides its words. */
export interface Asking {
  mode: ChatMode;
  preset?: Preset;
  personId?: string;
}

interface AssistantBoxProps {
  field: RefObject<HTMLTextAreaElement | null>;
  /** What is typed and not sent: a talk's strip takes it over, and gives it back. */
  draft: string;
  onDraft: (draft: string) => void;
  /** The chat's side of the switch: the next question carries it. */
  mode: ChatMode;
  onMode: (mode: ChatMode) => void;
  /** The open chat's answer is being written: Send is Stop, Enter waits and Esc stops it. */
  writing: boolean;
  /** A new chat: "Don't save this chat" shows. */
  fresh: boolean;
  dontSave: boolean;
  onDontSave: (dontSave: boolean) => void;
  /** Why the last question wasn't taken, read out as it changes. */
  refusal: string | null;
  /** The model is partly on the CPU while the open chat's answer is written. */
  slow: boolean;
  /** Turns the microphone on: only ever for a press. */
  onTalk: () => void;
  talkButton: RefObject<HTMLButtonElement | null>;
  /** Talk was pressed, and whether it starts isn't known yet. */
  talkStarting: boolean;
  /** It waits for the last talk to close: pressing again gives it up. */
  talkWaiting: boolean;
  /** One runs in another chat, and only one can. */
  talkElsewhere: boolean;
  /** How the chat's last talk ended; null once that is old news. */
  talkEnded: ReactNode;
  /** True once the question is taken: the field empties. */
  onSend: (text: string) => Promise<boolean>;
  onStop: () => void;
}

// The box under the thread: the switch, the field, Talk and Send in one row (the switch on its own row
// above when the box is narrow). Enter sends the trimmed text, Shift+Enter makes a new line and Esc
// does the nearest thing: it closes the / picker, else stops the answer being written. Typing / at
// the start of the field opens step one's commands directly above it.
export function AssistantBox({
  field,
  draft,
  onDraft,
  mode,
  onMode,
  writing,
  fresh,
  dontSave,
  onDontSave,
  refusal,
  slow,
  onTalk,
  talkButton,
  talkStarting,
  talkWaiting,
  talkElsewhere,
  talkEnded,
  onSend,
  onStop,
}: AssistantBoxProps) {
  const talkOff = talkElsewhere || (talkStarting && !talkWaiting);
  const ids = useId();
  const [active, setActive] = useState(0);
  const [closedOn, setClosedOn] = useState<string | null>(null); // the draft Escape closed the picker on
  const sending = useRef(false);
  const typed = /^\/(\S*)$/.exec(draft);
  const commands = typed ? strings.commandLines.filter(([command]) => command.startsWith(`/${typed[1].toLowerCase()}`)) : [];
  const picking = commands.length > 0 && closedOn !== draft;
  const current = Math.min(active, commands.length - 1);
  const optionId = (n: number) => `${ids}-command-${n}`;

  function type(value: string) {
    onDraft(value);
    setActive(0);
    setClosedOn(null); // Escape closes the picker on one draft: any change may open it again
  }

  function pick(command: string) {
    type(`${command} `);
    field.current?.focus();
  }

  async function send() {
    const text = draft.trim();
    if (!text || writing || sending.current) return;
    sending.current = true;
    const taken = await onSend(text).catch(() => false);
    sending.current = false;
    if (taken) type("");
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (picking && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
      event.preventDefault();
      setActive((current + (event.key === "ArrowDown" ? 1 : commands.length - 1)) % commands.length);
    } else if (event.key === "Escape") {
      if (picking) setClosedOn(draft);
      else if (writing) onStop();
    } else if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault(); // no new line: Enter sends, or waits while an answer is written
      if (picking) pick(commands[current][0]);
      else if (!event.repeat) void send(); // a held Enter sends once
    }
  }

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        void send();
      }}
      className="assistant-box shrink-0 px-[var(--gutter)] pt-3 pb-6 short:pt-2 short:pb-3"
    >
      <div className="box-grid">
        {picking && (
          <ul id={`${ids}-commands`} role="listbox" aria-label={strings.commands} className="pb-2 [grid-area:picker]">
            {commands.map(([command, line], n) => (
              <li
                key={command}
                id={optionId(n)}
                role="option"
                aria-selected={n === current}
                onMouseDown={(event) => event.preventDefault()} // the focus stays in the field
                onClick={() => pick(command)}
                className={cn("flex cursor-pointer items-baseline gap-3 rounded-lg px-3 py-1.5", n === current && "bg-band")}
              >
                <b className="font-semibold">{command}</b>
                <span className="text-[13px] leading-5 text-muted">{line}</span>
              </li>
            ))}
          </ul>
        )}
        <ModeSwitch mode={mode} onMode={onMode} />
        <textarea
          ref={field}
          rows={1}
          value={draft}
          onChange={(event) => type(event.target.value)}
          onKeyDown={onKeyDown}
          aria-label={strings.assistantLabel}
          aria-controls={picking ? `${ids}-commands` : undefined}
          aria-activedescendant={picking ? optionId(current) : undefined}
          placeholder={strings.assistantPlaceholder}
          maxLength={MAX_QUESTION}
          autoComplete="off"
          // grows with its text to eight lines, then scrolls
          className="max-h-[calc(8*23px+17px)] min-h-10 min-w-0 resize-none overflow-y-auto rounded-[10px] bg-band px-3 py-[8.5px] text-ink field-sizing-content [grid-area:field] placeholder:text-muted"
        />
        <button
          ref={talkButton}
          type="button"
          disabled={writing}
          aria-disabled={talkOff || undefined} // not `disabled`, which would drop the focus
          onKeyDown={(event) => {
            if (event.repeat && event.key === "Enter") event.preventDefault(); // held, it presses once
          }}
          onClick={(event) => {
            // the second half of a double click on End talk, which stood here, is no press on Talk
            if (event.detail <= 1 && !talkOff) onTalk();
          }}
          className={TALK}
        >
          {talkStarting ? strings.talkOpening : strings.talk}
        </button>
        {writing ? (
          <button type="button" onClick={onStop} className={SEND}>
            {strings.stop}
          </button>
        ) : (
          <button type="submit" className={SEND}>
            {strings.send}
          </button>
        )}
      </div>
      <div className="pt-1 text-[13px] leading-5 text-muted">
        {fresh && <DontSave checked={dontSave} onChange={onDontSave} />}
        {talkEnded && <p className="mt-1">{talkEnded}</p>}
        <div aria-live="polite">{refusal && <p className="mt-1">{refusal}</p>}</div>
        {slow && <p className="mt-1">{strings.cpuSlow}</p>}
      </div>
    </form>
  );
}

/** My meetings or General, as a radio group in a band well; the arrow keys move between them. */
export function ModeSwitch({
  mode,
  onMode,
  className = "h-10 bg-band [grid-area:switch]",
  side: colours = (chosen) => cn("rounded-lg", chosen ? "bg-band-deep text-ink" : "text-muted hover:text-ink"),
}: {
  mode: ChatMode;
  onMode: (mode: ChatMode) => void;
  className?: string;
  side?: (chosen: boolean) => string;
}) {
  const sides: [ChatMode, string][] = [
    ["meetings", strings.myMeetings],
    ["general", strings.general],
  ];
  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
    event.preventDefault();
    const next = mode === "meetings" ? "general" : "meetings";
    onMode(next);
    event.currentTarget.querySelector<HTMLElement>(`[data-mode="${next}"]`)?.focus();
  }
  return (
    <div
      role="radiogroup"
      aria-label={strings.askIn}
      onKeyDown={onKeyDown}
      className={cn("inline-flex gap-0.5 justify-self-start rounded-[10px] p-1", className)}
    >
      {sides.map(([side, label]) => (
        <button
          key={side}
          type="button"
          role="radio"
          data-mode={side}
          aria-checked={mode === side}
          tabIndex={mode === side ? 0 : -1}
          onClick={() => onMode(side)}
          className={cn(
            "inline-flex items-center gap-1.5 px-2.5 text-[13px] leading-5 font-semibold whitespace-nowrap transition-colors",
            colours(mode === side),
          )}
        >
          {mode === side && <CheckIcon className="-ml-0.5" />}
          {label}
        </button>
      ))}
    </div>
  );
}

/** "Don't save this chat", its box drawn as the Done box. */
function DontSave({ checked, onChange }: { checked: boolean; onChange: (checked: boolean) => void }) {
  return (
    <label className="group relative mt-1 inline-flex cursor-pointer items-center gap-2 rounded-sm hover:text-ink">
      <input type="checkbox" className="peer sr-only" checked={checked} onChange={(event) => onChange(event.target.checked)} />
      <span
        aria-hidden="true"
        className="inline-flex size-4 items-center justify-center rounded-sm border-[1.5px] border-rule/60 text-pad transition-colors group-hover:border-rule peer-checked:border-rule peer-checked:bg-rule peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-rule"
      >
        {checked && <CheckIcon width={12} height={12} strokeWidth={2} />}
      </span>
      {strings.dontSave}
    </label>
  );
}

/** The starters a new chat offers, each only when Evra has what it needs to answer it. */
function starterList(mode: ChatMode, starters: Starters | null): (Asking & { text: string })[] {
  if (mode === "general") return strings.generalStarters.map((text) => ({ text, mode }));
  if (starters === null) return [];
  const { catch_up: catchUp, open_from_last: last } = starters;
  return [
    starters.promised_this_week && { text: strings.starterPromised, mode, preset: "promised_this_week" as const },
    starters.overdue && { text: strings.starterOverdue, mode, preset: "overdue" as const },
    starters.decided_last_week && { text: strings.starterDecided, mode, preset: "decided_last_week" as const },
    catchUp && { text: strings.starterCatchUp(catchUp.name), mode, preset: "catch_up" as const, personId: catchUp.id },
    last && { text: strings.starterOpenFromLast(last.name), mode, preset: "open_from_last" as const, personId: last.id },
  ].filter((starter) => starter !== false && starter !== null);
}

/** The empty thread's starters, at its foot; General shows two plain ones instead. */
export function StarterButtons({
  mode,
  starters,
  onAsk,
}: {
  mode: ChatMode;
  starters: Starters | null;
  onAsk: (text: string, asking: Asking) => void;
}) {
  const shown = starterList(mode, starters);
  if (shown.length === 0) return null;
  return (
    <div className="measure flex flex-wrap gap-2">
      {shown.map(({ text, ...asking }) => (
        <button key={text} type="button" onClick={() => onAsk(text, asking)} className={BAND_BUTTON}>
          {text}
        </button>
      ))}
    </div>
  );
}
