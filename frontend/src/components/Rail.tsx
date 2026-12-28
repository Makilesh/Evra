import { useEffect, useId, useState, type ReactNode, type Ref } from "react";
import type { Levels, MicList, RecordingPhase, RecordingState } from "@/bridge";
import { Banner } from "@/components/Banner";
import { ChatIcon, ChevronIcon, DocumentIcon, PromisesIcon, SettingsIcon } from "@/components/icons";
import { LevelMeter } from "@/components/LevelMeter";
import { Wordmark } from "@/components/Wordmark";
import { formatClock } from "@/format";
import { strings } from "@/strings";
import type { StartError } from "@/useEvra";

/** What the pad shows. */
export type Page = "meeting" | "settings" | "promises" | "assistant" | "documents";

interface RailProps {
  appName: string;
  recording: RecordingState;
  levels: Levels;
  mics: MicList | null;
  startError: StartError | null;
  onStart: (mic: string) => void;
  onStop: () => void;
  onDismissError: () => void;
  onRefreshMics: () => void;
  /** The rail's links keep the open page's fill. */
  page: Page;
  onOpenPage: (page: Exclude<Page, "meeting">) => void;
  /** How many promises are open; null until Python has listed them. */
  promiseCount: number | null;
  settingsButtonRef?: Ref<HTMLButtonElement>;
  /** Whether Web answers is on; undefined until settings load, when the claim that holds either
   *  way ("Your meetings stay on this PC") shows. */
  webAnswers?: boolean;
  now?: () => number;
  /** The meetings list, placed between the record block and the microphone. */
  children?: ReactNode;
}

// A page in the rail, as Windows apps place navigation: the icon and the word in chipboard ink;
// hover fills chipboard-well, and the open page keeps that fill with ink text.
const RAIL_LINK =
  "-mx-1.5 flex h-9 w-[calc(100%+0.75rem)] items-center gap-2.5 rounded-[10px] px-3 font-semibold text-chip-ink transition-colors hover:bg-chip-well hover:text-ink aria-[current=page]:bg-chip-well aria-[current=page]:text-ink short:h-8";

function useElapsed(startedAt: number | null, now: () => number): number {
  const [, tick] = useState(0);
  useEffect(() => {
    if (startedAt === null) return;
    const timer = window.setInterval(() => tick((n) => n + 1), 1000);
    return () => window.clearInterval(timer);
  }, [startedAt]);
  return startedAt === null ? 0 : now() - startedAt;
}

const BUSY: Record<Exclude<RecordingPhase, "idle" | "recording">, string> = {
  loading: strings.loading,
  stopping: strings.stopping,
  processing: strings.writingNote,
};

// The chipboard rail: the wordmark, the record block, the meetings, the microphone.
export function Rail({
  appName,
  recording,
  levels,
  mics,
  startError,
  onStart,
  onStop,
  onDismissError,
  onRefreshMics,
  page,
  onOpenPage,
  promiseCount,
  settingsButtonRef,
  webAnswers,
  now = Date.now,
  children,
}: RailProps) {
  const [picked, setPicked] = useState<string | null>(null);
  const micId = useId();
  const phase = recording.state;
  const chosen = picked ?? mics?.chosen ?? "";
  const known = mics?.mics ?? [];
  const elapsed = useElapsed(phase === "recording" ? (recording.started_at ?? null) : null, now);

  return (
    <aside className="flex h-full min-h-0 flex-col bg-chip shadow-[inset_-1px_0_0_var(--chip-edge)]">
      <div className="px-[18px] pt-[22px] short:pt-3.5">
        <Wordmark label={appName} />
        <p className="mt-[9px] text-[13px] leading-[18px] text-chip-ink short:sr-only">{webAnswers === false ? strings.claim : strings.claimWeb}</p>
      </div>

      <div className="px-[18px] pt-5 short:pt-3.5">
        {phase === "recording" ? (
          <div className="rounded-[11px] bg-rec-fill p-3 text-on-rec short:py-2.5">
            <div className="flex items-center gap-3">
              <div className="min-w-0 flex-1">
                <p className="caps flex items-center gap-1.5 text-[13px] leading-4">
                  <span aria-hidden="true" className="rec-pulse size-2 rounded-full bg-on-rec" />
                  {strings.liveNow}
                </p>
                <p
                  role="timer"
                  aria-label={strings.recordingTime}
                  className="font-display text-[28px] leading-8 font-bold tabular-nums"
                >
                  {formatClock(elapsed)}
                </p>
              </div>
              <button
                type="button"
                onClick={onStop}
                className="h-9 shrink-0 rounded-lg bg-on-rec px-4 font-semibold text-rec-fill hover:bg-on-rec/90"
              >
                {strings.stop}
              </button>
            </div>
            <div className="mt-2.5 grid grid-cols-2 gap-3">
              <LevelMeter label={strings.you} value={levels.you} />
              <LevelMeter label={strings.them} value={levels.them} />
            </div>
          </div>
        ) : phase === "idle" ? (
          <button
            type="button"
            onClick={() => onStart(chosen)}
            className="flex h-12 w-full items-center gap-3 rounded-[11px] bg-ink px-4 font-semibold text-pad transition-colors hover:bg-ink/88 short:h-11"
          >
            <span aria-hidden="true" className="size-3 rounded-full bg-rec" />
            {strings.record}
          </button>
        ) : (
          <button
            type="button"
            disabled
            className={
              "flex h-12 w-full items-center gap-3 rounded-[11px] px-4 font-semibold text-pad short:h-11 " +
              (phase === "processing" ? "bg-rule" : "bg-ink")
            }
          >
            {BUSY[phase]}
          </button>
        )}
      </div>

      {startError && (
        <div className="px-[18px] pt-2.5">
          <Banner message={startError.error} hint={startError.hint} onDismiss={onDismissError} />
        </div>
      )}

      <div className="px-[18px] pt-3 short:pt-2">
        <button
          type="button"
          onClick={() => onOpenPage("promises")}
          aria-current={page === "promises" ? "page" : undefined}
          className={RAIL_LINK}
        >
          <PromisesIcon />
          {strings.promises}{" "}
          {promiseCount ? (
            <span className="ml-auto text-[13px] leading-[18px] font-medium tabular-nums">
              <span aria-hidden="true">{promiseCount}</span>
              <span className="sr-only">{strings.openCount(promiseCount)}</span>
            </span>
          ) : null}
        </button>
        {/* Right under Promises, drawn the same way, with its chord as Settings shows its own. */}
        <button
          type="button"
          onClick={() => onOpenPage("assistant")}
          aria-current={page === "assistant" ? "page" : undefined}
          className={RAIL_LINK}
        >
          <ChatIcon />
          {strings.assistant}
          <span aria-hidden="true" className="kbd ml-auto font-medium max-[860px]:hidden short:hidden">
            {strings.assistantShortcut}
          </span>
        </button>
        {/* Right under the Assistant, whose My meetings answers search the documents too. */}
        <button
          type="button"
          onClick={() => onOpenPage("documents")}
          aria-current={page === "documents" ? "page" : undefined}
          className={RAIL_LINK}
        >
          <DocumentIcon />
          {strings.documents}
          <span aria-hidden="true" className="kbd ml-auto font-medium max-[860px]:hidden short:hidden">
            {strings.documentsShortcut}
          </span>
        </button>
      </div>

      {children}

      <div className="px-[18px] pt-3 pb-4 shadow-[inset_0_1px_0_var(--chip-edge)] short:pt-2.5 short:pb-3">
        <label htmlFor={micId} className="caps block text-[13px] leading-4 text-chip-ink short:sr-only">
          {strings.microphone}
        </label>
        <div className="relative mt-1.5 short:mt-0">
          <select
            id={micId}
            value={chosen}
            disabled={phase !== "idle"}
            onChange={(event) => setPicked(event.target.value)}
            onFocus={onRefreshMics}
            className="h-10 w-full appearance-none truncate rounded-[10px] bg-chip-well pr-8 pl-3 text-ink disabled:text-chip-ink"
          >
            <option value="">{strings.windowsDefault(mics?.default ?? "")}</option>
            {chosen !== "" && !known.includes(chosen) && <option value={chosen}>{strings.notConnected(chosen)}</option>}
            {known.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
          <ChevronIcon className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 text-chip-ink" />
        </div>
        {/* Settings sits at the foot of the navigation, as Windows apps place it. */}
        <button
          ref={settingsButtonRef}
          type="button"
          onClick={() => onOpenPage("settings")}
          aria-current={page === "settings" ? "page" : undefined}
          className={`mt-2.5 short:mt-1.5 ${RAIL_LINK}`}
        >
          <SettingsIcon />
          {strings.settings}
          <span aria-hidden="true" className="kbd ml-auto font-medium max-[860px]:hidden short:hidden">
            {strings.settingsShortcut}
          </span>
        </button>
      </div>
    </aside>
  );
}
