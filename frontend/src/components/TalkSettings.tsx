import { type KeyboardEvent, useId, useLayoutEffect, useRef, useState } from "react";
import type { TalkStart, VoiceState } from "@/bridge";
import { CheckIcon, PlayIcon, StopIcon } from "@/components/icons";
import { cn } from "@/lib/utils";
import { size, sizeOfBytes, strings } from "@/strings";
import type { Voices } from "@/useVoices";

const STARTS: { id: TalkStart; name: string }[] = [
  { id: "general", name: strings.general },
  { id: "meetings", name: strings.myMeetings },
];

/** A held Enter presses once: the button it is on may have become another by then. */
function pressOnce(event: KeyboardEvent) {
  if (event.key === "Enter" && event.repeat) event.preventDefault();
}

// The Talk row's controls: the voices' download, then the voice and where Talk starts.
export function TalkSettings({ state, voices }: { state: VoiceState; voices: Voices }) {
  const choices = useRef<HTMLDivElement>(null);
  const downloadFocused = useRef(false);
  // The download is over and its button gone: the focus it had goes to the chosen voice.
  useLayoutEffect(() => {
    if (!state.ready || !downloadFocused.current) return;
    downloadFocused.current = false;
    choices.current?.querySelector<HTMLInputElement>("input:checked")?.focus();
  }, [state.ready]);

  // Read out what changes while the page is open, not what it opened with.
  const phase = state.ready ? "ready" : state.download.state;
  const [openedAs] = useState(phase);
  const [changed, setChanged] = useState(false);
  if (!changed && phase !== openedAs) setChanged(true);

  return (
    <>
      <p role="status" className="sr-only">
        {changed ? strings.voicesPhases[phase] : ""}
      </p>
      {state.ready ? (
        <div ref={choices} className="grid max-w-[22rem] gap-5">
          <VoicePicker state={state} voices={voices} />
          <StartPicker startsIn={state.starts_in} onChoose={voices.chooseStart} />
        </div>
      ) : (
        <VoicesDownload state={state} voices={voices} onFocused={(focused) => (downloadFocused.current = focused)} />
      )}
    </>
  );
}

// One line and one button, the same button throughout, so the focus stays on it as Download
// turns to Stop and to Try again.
export function VoicesDownload({
  state,
  voices,
  onFocused,
  missing = strings.voicesMissing,
}: {
  state: VoiceState;
  voices: Voices;
  onFocused?: (focused: boolean) => void;
  /** The line before a download. */
  missing?: string;
}) {
  const { state: phase, done, total, reason } = state.download;
  const failed = phase === "failed";
  const stopping = phase === "stopping";
  const running = phase === "running" || stopping;
  const share = total > 0 ? Math.min(1, done / total) : 0;
  let line = missing;
  let action = strings.downloadVoices(size(state.download_mb));
  if (running) {
    line = strings.bytesOf(sizeOfBytes(done), total > 0 ? sizeOfBytes(total) : size(state.download_mb));
    action = stopping ? strings.stoppingSetup : strings.stopSetup;
  } else if (failed) {
    line = strings.voicesFailures[reason || "error"];
    action = strings.tryAgain;
  }
  return (
    <div
      className={cn(
        "flex max-w-[30rem] items-center gap-4 px-4 py-3",
        failed ? "rounded-[10px] bg-band-deep" : "rounded-lg bg-band",
      )}
    >
      {/* as tall as a line with its progress, so the button stays where it was pressed */}
      <div className="flex min-h-[2.1875rem] min-w-0 flex-1 flex-col justify-center">
        <p
          key={failed ? "failed" : "line"} // a new element, so the alert is read out
          role={failed ? "alert" : undefined}
          className={cn("tabular-nums", failed && "font-semibold")}
        >
          {line}
        </p>
        {running && (
          <span
            role="progressbar"
            aria-label={strings.voicesProgress}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.floor(share * 100)}
            className="mt-2 block h-1 overflow-hidden rounded-full bg-band-deep"
          >
            <span
              className="meter-fill block h-full w-full bg-rule motion-reduce:transition-none"
              style={{ transform: `scaleX(${share})` }}
            />
          </span>
        )}
      </div>
      <button
        type="button"
        aria-disabled={stopping || undefined} // not `disabled`, which would drop the focus
        onClick={(event) => {
          // a double click's second half lands on the Stop that its first half brought
          if (stopping || event.detail > 1) return;
          if (running) voices.stopDownload();
          else voices.download();
        }}
        onKeyDown={pressOnce}
        onFocus={() => onFocused?.(true)}
        onBlur={(event) => {
          // another window taking over leaves the button the page's focused element
          if (document.activeElement !== event.currentTarget) onFocused?.(false);
        }}
        className={cn(
          "inline-flex h-8 shrink-0 items-center rounded-lg px-3 text-[13px] leading-5 font-semibold transition-colors",
          failed ? "bg-ink text-pad hover:bg-ink/88" : "bg-pad",
          !failed && (stopping ? "cursor-not-allowed text-muted" : "hover:bg-band-deep"),
        )}
      >
        {action}
      </button>
    </div>
  );
}

function VoicePicker({ state, voices }: { state: VoiceState; voices: Voices }) {
  const id = useId();
  return (
    <div>
      <h3 id={id} className="caps text-[13px] leading-4 text-muted">
        {strings.voice}
      </h3>
      {/* two columns of equal rows: the group holds only its radios, and hearing a voice
          doesn't choose it */}
      <div className="mt-2 flex gap-2">
        <div role="radiogroup" aria-labelledby={id} className="grid min-w-0 flex-1 gap-1">
          {state.voices.map((voice) => (
            <Choice
              key={voice.id}
              group={id}
              name={voice.name}
              chosen={voice.id === state.voice}
              onChoose={() => voices.chooseVoice(voice.id)}
            />
          ))}
        </div>
        <div className="grid shrink-0 gap-1">
          {state.voices.map((voice) => {
            const playing = voice.id === state.playing;
            return (
              <button
                key={voice.id}
                type="button"
                aria-label={playing ? strings.stopVoice(voice.name) : strings.playVoice(voice.name)}
                onClick={() => (playing ? voices.stop() : void voices.play(voice.id))}
                onKeyDown={pressOnce}
                className={cn(
                  "inline-flex h-8 w-[4.75rem] items-center gap-1.5 rounded-lg px-2.5 text-[13px] leading-5 font-semibold transition-colors",
                  playing ? "bg-rule text-pad hover:bg-rule-ink" : "bg-band hover:bg-band-deep",
                )}
              >
                {playing ? <StopIcon /> : <PlayIcon />}
                {playing ? strings.stop : strings.play}
              </button>
            );
          })}
        </div>
      </div>
      <p role="status" className={cn("text-[13px] leading-5 text-muted", voices.problem && "mt-2")}>
        {voices.problem && strings.voiceProblems[voices.problem]}
      </p>
    </div>
  );
}

function StartPicker({ startsIn, onChoose }: { startsIn: TalkStart; onChoose: (where: TalkStart) => void }) {
  const id = useId();
  const why = useId();
  return (
    <div>
      <h3 id={id} className="caps text-[13px] leading-4 text-muted">
        {strings.talkStartsIn}
      </h3>
      <div role="radiogroup" aria-labelledby={id} className="mt-2 flex gap-2">
        {STARTS.map((start) => (
          <Choice
            key={start.id}
            group={id}
            name={start.name}
            chosen={start.id === startsIn}
            onChoose={() => onChoose(start.id)}
            whyNot={start.id === "meetings" ? why : undefined} // a talk is in General for now
          />
        ))}
      </div>
      <p id={why} className="mt-1 text-[13px] leading-5 text-muted">
        {strings.talkNotMeetings}
      </p>
    </div>
  );
}

// A radio drawn as the themes are: the chosen one fills band-deep and has the check.
// `whyNot`, the id of the reason, turns it off.
function Choice({
  group,
  name,
  chosen,
  onChoose,
  whyNot,
}: {
  group: string;
  name: string;
  chosen: boolean;
  onChoose: () => void;
  whyNot?: string;
}) {
  return (
    <label
      className={cn(
        "relative flex h-8 min-w-0 flex-1 items-center gap-1.5 rounded-lg px-2.5 font-semibold transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-rule",
        whyNot ? "cursor-not-allowed text-muted" : "cursor-pointer",
        chosen ? "bg-band-deep" : !whyNot && "hover:bg-band",
      )}
    >
      <input
        type="radio"
        name={group}
        checked={chosen}
        onChange={onChoose}
        disabled={whyNot !== undefined}
        aria-describedby={whyNot}
        className="sr-only"
      />
      {chosen ? <CheckIcon /> : <span aria-hidden="true" className="size-4" />}
      {name}
    </label>
  );
}
