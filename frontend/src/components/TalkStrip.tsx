import { type CSSProperties, type KeyboardEvent, type RefObject, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { onEvent, type TalkState } from "@/bridge";
import { MAX_QUESTION } from "@/components/AssistantBox";
import { CheckIcon } from "@/components/icons";
import { VoicesDownload } from "@/components/TalkSettings";
import { cn } from "@/lib/utils";
import { strings, talkWord } from "@/strings";
import type { Talk } from "@/useTalk";
import { useVoices } from "@/useVoices";

/** What the microphone does, under the word. */
function micLine({ state, mic }: TalkState, ending: boolean): string {
  if (ending) return strings.talkMicClosing;
  if (state === "opening") return strings.talkMicOpening;
  if (state === "thinking") return strings.talkMicStillOn;
  return state === "speaking" ? strings.talkMicIgnored : strings.talkMicOn(mic);
}

/** A select's list is open: its Escape closes it. (`:open` is unknown to older engines.) */
function inOpenMenu(target: EventTarget | null): boolean {
  try {
    return target instanceof HTMLSelectElement && target.matches(":open");
  } catch {
    return false;
  }
}

const BUTTON = "inline-flex h-9 shrink-0 items-center rounded-lg px-3.5 font-semibold whitespace-nowrap aria-disabled:cursor-default aria-disabled:opacity-70";

interface TalkStripProps {
  talk: Talk;
  state: TalkState;
  field: RefObject<HTMLTextAreaElement | null>;
  /** The box's own draft, which goes on here. */
  draft: string;
  onDraft: (draft: string) => void;
  /** False when the words were not taken: they are back in the field. */
  onSay: (text: string) => Promise<boolean>;
  /** The box was on My meetings, which a talk can't use yet. */
  fromMeetings: boolean;
}

// A talk, in the box's place: the mark and the state's word with what the microphone does, the
// switch, then a field to type in instead and the buttons. It is dark only while it listens. Esc
// cuts Evra off while it thinks or speaks, from anywhere in the window, unless something nearer
// takes it (an open menu or panel, a title being renamed).
export function TalkStrip({ talk, state, field, draft, onDraft, onSay, fromMeetings }: TalkStripProps) {
  const [notSent, setNotSent] = useState(false);
  const { ending, skipping, skip, end } = talk;
  const listening = state.state === "listening" && !ending;
  const interruptible = (state.state === "thinking" || state.state === "speaking") && !ending;

  useEffect(() => {
    if (!interruptible) return;
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented || event.repeat || event.isComposing) return;
      if (!inOpenMenu(event.target)) skip();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [interruptible, skip]);

  // Skip had the focus and is gone: the field takes it
  useLayoutEffect(() => {
    if (!interruptible && document.activeElement === document.body) field.current?.focus();
  }, [interruptible, field]);

  async function send() {
    const text = draft.trim();
    if (!text || ending) return;
    setNotSent(false);
    setNotSent(!(await onSay(text)));
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    if (!event.repeat) void send(); // a held Enter sends once
  }

  return (
    <div className="assistant-box shrink-0 px-[var(--gutter)] pt-3 pb-6 short:pt-2 short:pb-3">
      <section aria-label={strings.talk} data-state={ending ? "ending" : state.state} className="talk-strip">
        <Mark key={listening ? "level" : "own"} level={listening} />
        {/* read out by the thread's live region, so by one alone */}
        <div className="min-w-0">
          <p className="caps text-[28px] leading-[30px]">{talkWord(state, ending)}</p>
          <p title={state.mic || undefined} className="talk-line line-clamp-2 text-[13px] leading-5 text-[var(--strip-muted)]">
            {micLine(state, ending)}
          </p>
        </div>
        <TalkSwitch />
        {(state.problem || fromMeetings) && !ending && (
          <p className={cn("col-span-full -mt-1 text-[13px] leading-5", !state.problem && "text-[var(--strip-muted)]")}>
            {state.problem ? strings.talkProblems[state.problem] : strings.talkInGeneral}
          </p>
        )}
        <div className="col-span-full flex items-end gap-2.5">
          <textarea
            ref={field}
            rows={1}
            value={draft}
            onChange={(event) => {
              onDraft(event.target.value);
              setNotSent(false);
            }}
            onKeyDown={onKeyDown}
            aria-label={strings.typeInstead}
            placeholder={strings.typeInsteadPlaceholder}
            maxLength={MAX_QUESTION}
            autoComplete="off"
            className="talk-soft max-h-[calc(4*23px+13px)] min-h-9 min-w-0 flex-1 resize-none overflow-y-auto rounded-lg px-3 py-[6.5px] field-sizing-content placeholder:text-[var(--strip-quiet)]"
          />
          {interruptible && (
            <button
              key="skip"
              type="button"
              aria-keyshortcuts="Escape"
              aria-disabled={skipping || undefined}
              onClick={skip}
              className={cn(BUTTON, "talk-main")}
            >
              {state.state === "speaking" ? strings.stopSpeaking : strings.skip}
              <kbd aria-hidden="true" className="ml-2 font-sans text-[12px] opacity-80">
                {strings.escKey}
              </kbd>
            </button>
          )}
          <EndTalk key="end" ending={ending} onEnd={end} main={!interruptible} />
        </div>
        {notSent && (
          <p role="alert" className="col-span-full -mt-1 text-[13px] leading-5">
            {strings.talkNotSent}
          </p>
        )}
      </section>
    </div>
  );
}

function EndTalk({ ending, onEnd, main }: { ending: boolean; onEnd: () => void; main: boolean }) {
  return (
    <button
      type="button"
      aria-disabled={ending || undefined} // not `disabled`, which would drop the focus
      onClick={(event) => {
        // the second half of a double click on Talk, which stood here, ends nothing
        if (event.detail <= 1) onEnd();
      }}
      className={cn(BUTTON, main ? "talk-main" : "talk-soft")}
    >
      {ending ? strings.endingTalk : strings.endTalk}
    </button>
  );
}

interface TalkElsewhereProps {
  talk: Talk;
  state: TalkState;
  /** Its chat's. */
  title: string;
  /** What takes the focus when the strip goes and had it. */
  next: () => HTMLElement | null | undefined;
  className?: string;
}

// A talk that is not in the chat that is open (it was left, and Python has not ended it): whose it
// is, what the microphone does, and End talk. The page's own box, and what is typed in it, stay.
export function TalkElsewhere({ talk, state, title, next, className }: TalkElsewhereProps) {
  const { ending, end } = talk;
  const listening = state.state === "listening" && !ending;
  const still = strings.talkStill(title);
  const strip = useRef<HTMLElement>(null);
  const goesOn = useRef(next);
  useLayoutEffect(() => {
    goesOn.current = next;
  });
  useLayoutEffect(() => {
    const here = strip.current;
    return () => {
      if (!here?.contains(document.activeElement)) return;
      // once it is off the page, and only if nothing else took the focus
      queueMicrotask(() => {
        if (document.activeElement === document.body || here.contains(document.activeElement)) goesOn.current()?.focus();
      });
    };
  }, []);
  return (
    <div className={cn("shrink-0 px-[var(--gutter)] pt-3", className)}>
      <section ref={strip} aria-label={still} data-state={ending ? "ending" : state.state} className="talk-strip talk-elsewhere">
        <Mark key={listening ? "level" : "own"} level={listening} />
        <div className="min-w-0">
          <p title={title} className="truncate text-[13px] leading-5 font-semibold">
            {still}
          </p>
          <p className="caps text-[28px] leading-[30px]">{talkWord(state, ending)}</p>
          <p title={state.mic || undefined} className="line-clamp-2 text-[13px] leading-5 text-[var(--strip-muted)]">
            {micLine(state, ending)}
          </p>
        </div>
        <EndTalk ending={ending} onEnd={end} main />
      </section>
    </div>
  );
}

const BARS = 12;
/** How far each bar is from the middle: 5 at either end, 0 for the two in it. */
const DISTANCES = Array.from({ length: BARS }, (_, n) => Math.floor(Math.abs(n - (BARS - 1) / 2)));

/** The strip's moving mark. Listening, the microphone's level runs out from its middle, written
 *  straight onto the bars: fifteen times a second is too often to draw the page again. */
function Mark({ level }: { level: boolean }) {
  const mark = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!level) return;
    const heard: number[] = [];
    return onEvent("talk.level", (payload) => {
      heard.unshift(Math.min(1, Math.max(0, (payload as { level: number }).level)));
      heard.length = Math.min(heard.length, BARS / 2);
      mark.current?.querySelectorAll("i").forEach((bar, n) => {
        const away = DISTANCES[n];
        bar.style.setProperty("--h", String((heard[away] ?? 0) * (1 - away * 0.12)));
      });
    });
  }, [level]);
  return (
    <span ref={mark} aria-hidden="true" className="talk-mark">
      {DISTANCES.map((away, n) => (
        <i key={n} style={{ "--i": n, "--shape": 1 - away * 0.16 } as CSSProperties} />
      ))}
    </span>
  );
}

/** The box's switch as a talk has it for now: General, and My meetings saying why not. */
function TalkSwitch() {
  const why = useId();
  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
    event.preventDefault(); // the arrows reach My meetings, to hear why, and choose nothing
    const sides = [...event.currentTarget.querySelectorAll<HTMLElement>('[role="radio"]')];
    sides.find((side) => side !== document.activeElement)?.focus();
  }
  const side = "inline-flex items-center gap-1.5 rounded-md px-2.5 text-[13px] leading-5 font-semibold whitespace-nowrap";
  return (
    <div role="radiogroup" aria-label={strings.askIn} onKeyDown={onKeyDown} className="talk-switch talk-soft inline-flex h-9 gap-0.5 rounded-[10px] p-1">
      <button
        type="button"
        role="radio"
        aria-checked={false}
        aria-disabled="true"
        aria-describedby={why}
        title={strings.talkNotMeetings}
        tabIndex={-1}
        className={cn(side, "cursor-not-allowed text-[var(--strip-quiet)]")}
      >
        {strings.myMeetings}
      </button>
      <button type="button" role="radio" aria-checked={true} tabIndex={0} className={cn(side, "talk-main")}>
        <CheckIcon className="-ml-0.5" />
        {strings.general}
      </button>
      <span id={why} hidden>
        {strings.talkNotMeetings}
      </span>
    </div>
  );
}

/** Talk was pressed with no voice on this PC: its download, in the box's place, and no microphone.
 *  Once it is here the box is back, and the owner presses Talk again. */
export function TalkNeedsVoice({ onReady, onNotNow }: { onReady: () => void; onNotNow: () => void }) {
  const voices = useVoices();
  const { state } = voices;
  const here = useRef<HTMLDivElement>(null);
  const ready = state?.ready === true;
  const readied = useRef(onReady);
  useEffect(() => {
    readied.current = onReady;
  });
  useEffect(() => {
    if (ready) readied.current();
  }, [ready]);
  // Talk had the focus and has gone: the panel takes it, one Tab before its button
  useLayoutEffect(() => {
    if (document.activeElement === document.body) here.current?.focus();
  }, []);
  return (
    <div ref={here} tabIndex={-1} className="flex shrink-0 flex-wrap items-center gap-2 px-[var(--gutter)] pt-3 pb-6 outline-none short:pt-2 short:pb-3">
      <div className="min-w-0 flex-[0_1_30rem]">
        {state && !ready ? (
          <VoicesDownload state={state} voices={voices} missing={strings.talkNeedsVoice} />
        ) : (
          <p className="rounded-lg bg-band px-4 py-3">{strings.talkNeedsVoice}</p>
        )}
      </div>
      <button
        type="button"
        onClick={onNotNow}
        className="h-8 rounded-lg px-3 text-[13px] leading-5 font-semibold text-muted transition-colors hover:bg-band hover:text-ink"
      >
        {strings.notNow}
      </button>
    </div>
  );
}
