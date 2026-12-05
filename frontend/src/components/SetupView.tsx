import { type CSSProperties, type ReactNode, type Ref, useEffect, useId, useRef, useState } from "react";
import type { SetupCheck, SetupOption, SetupRun, SetupStep } from "@/bridge";
import { Banner } from "@/components/Banner";
import { ArrowIcon, CardIcon, CheckIcon, CloseIcon, DiskIcon, MemoryIcon } from "@/components/icons";
import { phaseOf, reached } from "@/setupPhase";
import { size, sizeOfBytes, strings } from "@/strings";
import type { Setup } from "@/useSetup";

interface SetupViewProps {
  setup: Setup;
  /** First run: the whole window, put off with Set up later; from Settings: closed with Close. */
  firstRun: boolean;
  onClose: () => void;
  /** The run finished and the owner moves on: read the settings again. */
  onFinished: () => void;
}

/** What the welcome window adds to the setup pages (DESIGN.md, Welcome window). */
export interface WelcomeFrame {
  /** What Evra calls the owner, for "Evra is ready, {name}"; "" for no name. */
  name: string;
  /** Back to the microphone, from the choices. */
  onBack: () => void;
  /** The main window is opening: the button that opened it says so. */
  opening: boolean;
  /** A notice over the bar: the main window did not open. */
  notice: ReactNode;
}

const TRANSCRIPTS = "transcripts";

const nameOf = (id: string) => strings.setupNames[id] ?? id;

/** A setup can be chosen when it fits on the disk and this PC runs it (transcripts always do). */
function usable(option: SetupOption): boolean {
  return option.fits_disk && (option.id === TRANSCRIPTS || option.runs_on !== null);
}

/** Memory as sold: Windows reports a little less than the 16 or 32 GB on the box. */
const memoryGb = (ramMb: number) => Math.ceil(ramMb / 1024 / 2) * 2;

/** Graphics memory as people say it: Windows' MiB as "12", "11" or "5.5" (GB). */
function gib(mib: number): string {
  const value = mib / 1024;
  return String(value >= 9.95 ? Math.round(value) : Math.round(value * 10) / 10);
}

// First-run setup, laid out as Evra's first sheet: it looks at the PC, measures each setup
// against it, and downloads only after the owner chooses one; the rule is drawn as each part
// arrives, and the end is stamped. On first run it has the app's own rail, which tracks how far
// setup has got; from Settings it is a page on the pad.
export function SetupView({ setup, firstRun, onClose, onFinished }: SetupViewProps) {
  const { state } = setup;
  const phase = phaseOf(state.run);
  const page = <SetupPage setup={setup} firstRun={firstRun} onClose={onClose} onFinished={onFinished} />;
  if (!firstRun) return page;
  return (
    <div className="grid h-full grid-cols-[var(--rail-w)_minmax(0,1fr)]">
      <JourneyRail
        at={reached(phase, state.run, state.check !== null)}
        live={phase === "running"}
        stalled={phase === "stopped" || phase === "failed"}
      />
      <div className="min-h-0 min-w-0">{page}</div>
    </div>
  );
}

/** Setup's page for where it has got (choosing, running, done, ended), without a rail: in the
 *  welcome window the window's own rail tracks it. */
export function SetupPage({
  setup,
  firstRun,
  onClose,
  onFinished,
  welcome,
}: SetupViewProps & { welcome?: WelcomeFrame }) {
  const { state, check: look } = setup;
  const phase = phaseOf(state.run);

  // Look at the PC each time the choices show: as the page opens, and after a run, whose
  // downloads change what is left to download.
  useEffect(() => {
    if (phase === "choose") void look();
  }, [phase, look]);

  const run = state.run;
  const frame = { firstRun, onClose, welcome };
  if (phase === "choose") return <Chooser setup={setup} {...frame} />;
  if (run === null) return null;
  if (phase === "running") return <Running run={run} speed={state.speed} onStop={() => void setup.stop()} {...frame} />;
  if (phase === "done") {
    return (
      <Finished
        run={run}
        check={state.check}
        onOpen={onFinished}
        onSwitch={(id) => void setup.start(id)}
        {...frame}
      />
    );
  }
  return (
    <Ended
      run={run}
      onAgain={() => void setup.start(run.profile)}
      onChoose={setup.choose}
      onLater={() => void setup.skip()}
      {...frame}
    />
  );
}

// --- the frame: the sheet scrolls, its actions stay at its foot ---------------------------------

export interface FrameProps {
  firstRun: boolean;
  onClose: () => void;
  /** In the welcome window: its heading drags the window, and it leaves room for the window's
   *  own buttons at the top right. */
  welcome?: WelcomeFrame;
}

export function Frame({
  title,
  titleId,
  stamp,
  actions,
  firstRun,
  onClose,
  welcome,
  children,
}: FrameProps & { title: string; titleId?: string; stamp?: ReactNode; actions: ReactNode; children: ReactNode }) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []); // each phase is a frame of its own
  return (
    <div className="enter flex h-full min-h-0 flex-col">
      {/* in the welcome window the sheet starts under the strip that holds the window's buttons */}
      <div
        className={"setup-sheet min-h-0 flex-1 overflow-y-auto" + (welcome ? " mt-10" : "")}
        data-welcome={welcome ? "" : undefined}
      >
        <div className={"px-[var(--gutter)] pb-9 " + (welcome ? "pt-2" : "pt-[30px] short:pt-5")}>
          <header
            className={
              "flex max-w-[46rem] items-start justify-between gap-6" + (welcome ? " pywebview-drag-region" : "")
            }
          >
            <h1
              ref={heading}
              id={titleId}
              tabIndex={-1}
              className="font-display text-[clamp(2.25rem,4.6vw,3.75rem)] leading-[0.95] font-extrabold text-balance outline-none"
            >
              {title}
            </h1>
            {(stamp || !firstRun) && (
              // the stamp at the top right, as on a note, with Close after it from Settings
              <div className="flex shrink-0 items-start gap-3">
                {stamp}
                {!firstRun && (
                  <button
                    type="button"
                    aria-label={strings.setupClose}
                    title={strings.closeHint}
                    onClick={onClose}
                    className="mt-[0.15em] inline-flex size-8 shrink-0 items-center justify-center rounded-lg text-muted transition-colors hover:bg-band hover:text-ink"
                  >
                    <CloseIcon />
                  </button>
                )}
              </div>
            )}
          </header>
          {children}
        </div>
      </div>
      <div className="setup-bar shrink-0 px-[var(--gutter)] pt-1 pb-6 short:pb-4">
        {welcome?.notice && <div className="mb-2 basis-full">{welcome.notice}</div>}
        {actions}
      </div>
    </div>
  );
}

/** The one big action at the foot: Set up, Open. */
export function GoButton({
  ref,
  label,
  disabled = false,
  arrow = true,
  onClick,
}: {
  ref?: Ref<HTMLButtonElement>;
  label: string;
  disabled?: boolean;
  arrow?: boolean;
  onClick: () => void;
}) {
  return (
    <button
      ref={ref}
      type="button"
      disabled={disabled}
      onClick={onClick}
      className="setup-go inline-flex h-12 items-center gap-2.5 rounded-[11px] bg-ink pr-4 pl-5 font-semibold text-pad hover:bg-ink/88 disabled:cursor-not-allowed disabled:bg-ink/40 short:h-11"
    >
      {label}
      {arrow && <ArrowIcon />}
    </button>
  );
}

export function QuietButton({
  label,
  onClick,
  push = false,
  disabled = false,
}: {
  label: string;
  onClick: () => void;
  push?: boolean;
  disabled?: boolean;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className={
        "h-8 rounded-lg px-1.5 text-[13px] font-medium text-muted enabled:hover:bg-band enabled:hover:text-ink disabled:cursor-not-allowed" +
        (push ? " ml-auto" : "")
      }
    >
      {label}
    </button>
  );
}

// --- the rail on first run ------------------------------------------------------------------

/** The way through setup down the rail: setup's five steps, or the welcome window's seven. */
export function JourneyRail({
  at,
  live,
  stalled,
  steps = strings.setupJourney,
  finePrint = strings.setupFinePrint,
  dragged = false,
}: {
  at: number;
  live: boolean;
  stalled: boolean;
  steps?: string[];
  finePrint?: string;
  /** In the welcome window, the rail's head drags the window. */
  dragged?: boolean;
}) {
  return (
    <aside className="flex h-full min-h-0 flex-col bg-chip shadow-[inset_-1px_0_0_var(--chip-edge)]">
      <div className={"px-[18px] pt-[22px] short:pt-3.5" + (dragged ? " pywebview-drag-region" : "")}>
        <p className="font-display text-[30px] leading-none font-extrabold">{strings.appName}</p>
        <p className="mt-1.5 text-[13px] leading-[18px] text-chip-ink">{strings.claim}</p>
      </div>
      <ol
        aria-label={strings.setupJourneyLabel}
        className="setup-journey mx-2 mt-8 short:mt-4"
        style={{ "--reached": at, "--last": steps.length - 1 } as CSSProperties}
      >
        {steps.map((label, index) => {
          const state = index < at ? "done" : index === at ? (stalled ? "stalled" : "current") : "waiting";
          return (
            <li
              key={label}
              data-state={state}
              data-live={(live && index === at) || undefined}
              aria-current={index === at ? "step" : undefined}
            >
              <span className="journey-mark" aria-hidden="true">
                {state === "done" && <CheckIcon className="draw-in" />}
              </span>
              {label}
              {state === "done" && <span className="sr-only">{`, ${strings.stepStates.done}`}</span>}
            </li>
          );
        })}
      </ol>
      {finePrint && (
        <p className="mt-auto px-[18px] pt-6 pb-5 text-[13px] leading-[18px] text-chip-ink short:pt-4 short:pb-3.5">
          {finePrint}
        </p>
      )}
    </aside>
  );
}

// --- choosing ------------------------------------------------------------------------------

function Chooser({ setup, firstRun, onClose, welcome }: FrameProps & { setup: Setup }) {
  const { check, checking, checkFailed, refusal } = setup.state;
  const ids = useId();
  const [picked, setPicked] = useState("");
  // The suggestion is chosen first; a pick the latest look no longer offers goes back to it.
  const pickedOption = check?.options.find((one) => one.id === picked);
  const chosen = pickedOption && usable(pickedOption) ? picked : (check?.recommended ?? "");
  const option = check?.options.find((one) => one.id === chosen);
  const ready = option !== undefined && usable(option);
  const busy = checking && !check;
  const opening = welcome?.opening ?? false; // put off: the main window is opening

  const actions = (
    <>
      {refusal && (
        <div className="mb-2 basis-full">
          <Banner message={strings.setupRefusals[refusal]} />
        </div>
      )}
      <GoButton
        label={strings.setUpChoice(nameOf(chosen || check?.recommended || ""))}
        disabled={!ready || opening}
        onClick={() => void setup.start(chosen)}
      />
      {ready && (
        <span className="text-[13px] leading-5 text-muted tabular-nums">
          {option.download_mb > 0 ? strings.downloads(size(option.download_mb)) : strings.nothingToDownload}
        </span>
      )}
      {welcome && <QuietButton label={strings.back} onClick={welcome.onBack} disabled={opening} push />}
      {firstRun && (
        <QuietButton
          label={opening ? strings.openingApp : strings.setUpLater}
          onClick={() => void setup.skip()}
          disabled={opening}
          push={!welcome}
        />
      )}
    </>
  );

  return (
    <Frame title={strings.setupTitle} actions={actions} firstRun={firstRun} onClose={onClose} welcome={welcome}>
      <p className="mt-4 max-w-[36rem] text-ink/85 short:sr-only welcome:sr-only">{strings.setupLead}</p>
      {checkFailed && (
        <div className="mt-5 max-w-[46rem]">
          <Banner
            message={strings.checkFailed}
            hint={strings.checkFailedHint}
            action={{ label: strings.tryAgain, onClick: () => void setup.check() }}
          />
        </div>
      )}
      {/* one status for the look, rendered from the start so a screen reader hears it change */}
      <p role="status" className="sr-only">
        {busy ? strings.checkingPc : ""}
      </p>
      <ol className="mt-7 max-w-[46rem] short:mt-4 welcome:mt-4" aria-busy={busy}>
        <Row id={`${ids}-pc`} title={strings.setupThisPc}>
          {check ? <PcFacts check={check} /> : <Skeleton lines={1} />}
        </Row>
        <Row id={`${ids}-choose`} title={strings.setupChoose}>
          {check ? (
            <Options labelledBy={`${ids}-choose`} check={check} chosen={chosen} onChoose={setPicked} />
          ) : (
            <Skeleton lines={3} tall />
          )}
        </Row>
        <Row id={`${ids}-engine`} title={strings.setupEngineHead} last>
          {check ? <EngineLine check={check} chosen={chosen} onCheck={() => void setup.check()} /> : <Skeleton lines={1} />}
        </Row>
      </ol>
      {!firstRun && <p className="mt-7 max-w-[36rem] pl-[3rem] text-[13px] leading-5 text-muted">{strings.setupFinePrint}</p>}
    </Frame>
  );
}

// This PC: its graphics card, memory and free disk, each landing as it is read.
function PcFacts({ check }: { check: SetupCheck }) {
  const { pc } = check;
  return (
    <ul className="flex flex-wrap gap-x-7 gap-y-2">
      <Fact icon={<CardIcon />} index={0}>
        {pc.gpu ? strings.pcCard(pc.gpu, `${gib(pc.gpu_mb)} GB`) : strings.pcNoCard}
      </Fact>
      <Fact icon={<MemoryIcon />} index={1}>
        {strings.pcMemory(`${memoryGb(pc.ram_mb)} GB`)}
      </Fact>
      <Fact icon={<DiskIcon />} index={2}>
        {strings.pcFree(size(pc.free_mb))}
      </Fact>
    </ul>
  );
}

function Fact({ icon, index, children }: { icon: ReactNode; index: number; children: ReactNode }) {
  return (
    <li className="welcome-step flex items-center gap-2" style={{ "--i": index } as CSSProperties}>
      <span className="text-rule">{icon}</span>
      <span className="setup-fact font-semibold">{children}</span>
    </li>
  );
}

function Options({
  labelledBy,
  check,
  chosen,
  onChoose,
}: {
  labelledBy: string;
  check: SetupCheck;
  chosen: string;
  onChoose: (id: string) => void;
}) {
  const group = useId();
  return (
    <div role="radiogroup" aria-labelledby={labelledBy} className="setup-options">
      {check.options.map((option, index) => {
        const canChoose = usable(option);
        const isChosen = option.id === chosen;
        const suggested = option.id === check.recommended;
        // The radio is named by the setup's name alone; the rest of its row describes it.
        const id = `${group}-${option.id}`;
        const about = [suggested && `${id}-stamp`, `${id}-about`, `${id}-fit`].filter(Boolean).join(" ");
        return (
          <label
            key={option.id}
            className="setup-option welcome-step"
            data-chosen={isChosen || undefined}
            data-off={!canChoose || undefined}
            style={{ "--i": index } as CSSProperties}
          >
            <input
              type="radio"
              name={group}
              value={option.id}
              checked={isChosen}
              disabled={!canChoose}
              onChange={() => onChoose(option.id)}
              aria-labelledby={id}
              aria-describedby={about}
              className="sr-only"
            />
            <span className="setup-box" aria-hidden="true">
              {isChosen && <CheckIcon className="draw-in" />}
            </span>
            <span className="min-w-0">
              <span className="flex flex-wrap items-center gap-x-3.5 gap-y-1.5">
                <span id={id} className={"caps text-[28px] leading-[30px]" + (canChoose ? "" : " text-muted")}>
                  {nameOf(option.id)}
                </span>
                {suggested && (
                  <span
                    id={`${id}-stamp`}
                    className="stamp stamp-line stamp-press"
                    style={{ "--delay": "620ms" } as CSSProperties}
                  >
                    <span className="caps text-[13px] leading-4">{strings.suggestedHere}</span>
                  </span>
                )}
              </span>
              <span id={`${id}-about`} className="mt-1.5 block text-ink/85">
                {option.id === TRANSCRIPTS ? strings.transcriptsWhere : strings.setupBlurbs[option.id]}
              </span>
            </span>
            <Fit id={`${id}-fit`} option={option} check={check} index={index} />
          </label>
        );
      })}
    </div>
  );
}

/** What a setup needs of this PC: graphics memory on the card, or memory on the processor. */
function fitOf(option: SetupOption, check: SetupCheck) {
  const { pc } = check;
  const onProcessor =
    option.runs_on === "cpu" || (option.runs_on === null && pc.gpu_mb === 0 && option.need_ram_mb > 0);
  const [label, need, have, haveText] = onProcessor
    ? [strings.gaugeMemory, option.need_ram_mb, pc.ram_mb, String(memoryGb(pc.ram_mb))]
    : [strings.gaugeCard, option.need_gpu_mb, pc.gpu_mb, gib(pc.gpu_mb)];
  if (option.runs_on === null) {
    // It can't run here: say what this PC has instead (or that its processor is the reason).
    const why =
      onProcessor && need <= have
        ? strings.oldProcessor
        : !onProcessor && pc.gpu_mb === 0
          ? strings.noCardHere
          : strings.tooMuch(haveText);
    return { label, over: true, share: 1, value: strings.gaugeOver(gib(need)), line: why };
  }
  return {
    label,
    over: false,
    share: have > 0 ? Math.min(1, need / have) : 1,
    value: strings.gaugeOf(gib(need), haveText),
    line: strings.setupSpeed[option.runs_on],
  };
}

// The fit: how much of this PC the setup takes, how quick its notes are, and what it downloads.
function Fit({ id, option, check, index }: { id: string; option: SetupOption; check: SetupCheck; index: number }) {
  if (option.id === TRANSCRIPTS || !check.engine.available) {
    return (
      <span id={id} className="setup-fit">
        {option.id === TRANSCRIPTS ? (
          <span className="caps block text-[13px] leading-4 setup-quiet">{strings.noAiModel}</span>
        ) : (
          <span className="block text-[13px] leading-5 setup-quiet">{strings.noEngineHere}</span>
        )}
        <span className="mt-2 block text-[13px] leading-5 setup-quiet">{facts(option)}</span>
      </span>
    );
  }
  const fit = fitOf(option, check);
  return (
    <span id={id} className="setup-fit">
      <span className="flex items-baseline justify-between gap-3">
        <span className="caps text-[13px] leading-4 setup-quiet">{fit.label}</span>
        <span className="text-[13px] leading-4 font-semibold tabular-nums">{fit.value}</span>
      </span>
      <span className="setup-gauge mt-2" data-over={fit.over || undefined} aria-hidden="true">
        <span style={{ "--share": fit.share, "--i": index } as CSSProperties} />
      </span>
      <span className="mt-2 block text-[13px] leading-5 setup-quiet">{fit.line}</span>
      <span className="block text-[13px] leading-5 setup-quiet">{facts(option)}</span>
    </span>
  );
}

function facts(option: SetupOption): string {
  const download = option.download_mb > 0 ? strings.downloads(size(option.download_mb)) : strings.nothingToDownload;
  const parts = option.id === TRANSCRIPTS ? [download] : [option.note_model, download];
  if (!option.fits_disk) parts.push(strings.needsDisk(size(option.disk_mb)));
  return parts.join(" · ");
}

function EngineLine({ check, chosen, onCheck }: { check: SetupCheck; chosen: string; onCheck: () => void }) {
  const { engine } = check;
  if (!engine.available && engine.kind === "managed") return <p>{strings.noEngineHere}</p>;
  if (engine.kind === "external") return <p>{strings.engineExternal(engine.found)}</p>;
  return (
    <>
      <p className={chosen === TRANSCRIPTS ? "text-muted" : ""}>
        {strings.engineManaged(engine.download_mb > 0 ? size(engine.download_mb) : "")}
      </p>
      {engine.installed && !engine.found ? (
        <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] leading-5 text-muted">
          {strings.engineStopped}
          <button
            type="button"
            onClick={onCheck}
            className="rounded-md font-semibold text-ink underline decoration-rule underline-offset-[3px] hover:decoration-2"
          >
            {strings.checkAgain}
          </button>
        </p>
      ) : (
        engine.found && <p className="mt-2 text-[13px] leading-5 text-muted">{strings.engineOld(engine.found)}</p>
      )}
    </>
  );
}

// Blocks in band, in the shape of what is coming: the PC's line, or the setups.
function Skeleton({ lines, tall = false }: { lines: number; tall?: boolean }) {
  return (
    <div aria-hidden="true" className="grid gap-2">
      {Array.from({ length: lines }, (_, index) => (
        <span key={index} className={"skeleton block rounded-[11px] bg-band" + (tall ? " h-[100px]" : " h-[22px] max-w-[30rem]")} />
      ))}
    </div>
  );
}

// --- running and after -------------------------------------------------------------------

function totals(run: SetupRun): { done: number; total: number } {
  const downloads = run.steps.filter((step) => step.kind !== "check");
  return {
    done: downloads.reduce((sum, step) => sum + Math.min(step.done, step.total || step.done), 0),
    total: downloads.reduce((sum, step) => sum + step.total, 0),
  };
}

function Running({
  run,
  speed,
  onStop,
  firstRun,
  onClose,
  welcome,
}: FrameProps & { run: SetupRun; speed: number | null; onStop: () => void }) {
  const { done, total } = totals(run);
  const left = speed && total > done ? (total - done) / speed : null;
  const share = total > 0 ? Math.min(1, done / total) : 0;
  const percent = Math.floor(share * 100);
  const stopping = run.state === "stopping";
  const actions = (
    <>
      <button
        type="button"
        onClick={onStop}
        disabled={stopping}
        className="h-10 rounded-lg bg-band px-4 font-semibold text-ink hover:bg-band-deep disabled:cursor-not-allowed disabled:text-muted"
      >
        {stopping ? strings.stoppingSetup : strings.stopSetup}
      </button>
      <span className="text-[13px] leading-5 text-muted">{strings.stopKeeps}</span>
    </>
  );
  return (
    <Frame
      title={strings.settingUp(nameOf(run.profile))}
      actions={actions}
      firstRun={firstRun}
      onClose={onClose}
      welcome={welcome}
    >
      {total > 0 && (
        <div className="mt-5 max-w-[46rem]">
          <p className="flex flex-wrap items-baseline gap-x-3">
            <span className="font-display text-[28px] leading-8 font-bold tabular-nums">{strings.percent(percent)}</span>
            <span className="text-ink/85 tabular-nums">
              {strings.bytesOf(sizeOfBytes(done), sizeOfBytes(total))}
              {left !== null && ` · ${strings.timeLeft(left)}`}
            </span>
          </p>
          <span
            role="progressbar"
            aria-label={strings.setupProgress}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={percent}
            className="setup-total mt-3"
          >
            <span style={{ transform: `scaleX(${share})` }} />
          </span>
        </div>
      )}
      <Steps steps={run.steps} speed={speed} enter />
    </Frame>
  );
}

function Finished({
  run,
  check,
  onOpen,
  onSwitch,
  firstRun,
  onClose,
  welcome,
}: FrameProps & {
  run: SetupRun;
  check: SetupCheck | null;
  onOpen: () => void;
  onSwitch: (id: string) => void;
}) {
  const place = run.result.notes?.place ?? null;
  const transcripts = run.profile === TRANSCRIPTS;
  const lead = transcripts ? strings.setupDoneTranscripts : strings.setupDoneWhere[place ?? "gpu"];
  const lighter = run.result.lighter;
  const model = check?.options.find((one) => one.id === run.profile)?.note_model || nameOf(run.profile);
  // Provenance, as a note is stamped: set up on this PC, with which model, running where.
  const stamp = (
    <div className="stamp stamp-press" style={{ "--delay": "240ms" } as CSSProperties}>
      <p className="caps text-[15px] leading-4">{strings.setUpHere}</p>
      <p className="text-[13px] leading-4 font-medium">{transcripts ? nameOf(TRANSCRIPTS) : model}</p>
      {!transcripts && place && <p className="text-[13px] leading-4 font-medium">{strings.stampWhere[place]}</p>}
    </div>
  );
  const opening = welcome?.opening ?? false;
  const actions = firstRun ? (
    <GoButton label={opening ? strings.openingApp : strings.openApp} arrow={!opening} disabled={opening} onClick={onOpen} />
  ) : (
    <GoButton label={strings.setupFinished} onClick={onOpen} arrow={false} />
  );
  return (
    <Frame
      title={welcome?.name ? strings.setupDoneNamed(welcome.name) : strings.setupDone}
      stamp={stamp}
      actions={actions}
      firstRun={firstRun}
      onClose={onClose}
      welcome={welcome}
    >
      <p className="mt-4 max-w-[36rem] text-ink/85">{lead}</p>
      {lighter && (
        <div className="mt-5 max-w-[46rem]">
          <Banner
            message={strings.lighterOffer(nameOf(lighter))}
            action={{ label: strings.switchTo(nameOf(lighter)), onClick: () => onSwitch(lighter) }}
          />
        </div>
      )}
      <Steps steps={run.steps} speed={null} />
    </Frame>
  );
}

function Ended({
  run,
  onAgain,
  onChoose,
  onLater,
  firstRun,
  onClose,
  welcome,
}: FrameProps & {
  run: SetupRun;
  onAgain: () => void;
  onChoose: () => void;
  onLater: () => void;
}) {
  const failed = run.state === "failed";
  const opening = welcome?.opening ?? false;
  const actions = (
    <>
      <QuietButton label={strings.chooseAnother} onClick={onChoose} disabled={opening} />
      {firstRun && (
        <QuietButton label={opening ? strings.openingApp : strings.setUpLater} onClick={onLater} disabled={opening} />
      )}
    </>
  );
  return (
    <Frame
      title={strings.settingUp(nameOf(run.profile))}
      actions={actions}
      firstRun={firstRun}
      onClose={onClose}
      welcome={welcome}
    >
      <div className="mt-5 max-w-[46rem]">
        {failed ? (
          <Banner message={strings.setupFailures[run.failure ?? "error"]} action={{ label: strings.tryAgain, onClick: onAgain }} />
        ) : (
          <Banner message={strings.setupStopped} hint={strings.setupStoppedHint} action={{ label: strings.resume, onClick: onAgain }} />
        )}
      </div>
      <Steps steps={run.steps} speed={null} />
    </Frame>
  );
}

// Each part on the rule: the rule is drawn down to it once it is in, and runs while it comes.
function Steps({ steps, speed, enter = false }: { steps: SetupStep[]; speed: number | null; enter?: boolean }) {
  return (
    <ol aria-label={strings.setupParts} className="mt-7 max-w-[46rem]">
      {steps.map((step, index) => (
        <StepRow
          key={step.id}
          step={step}
          speed={step.state === "active" ? speed : null}
          index={index}
          first={index === 0}
          last={index === steps.length - 1}
          enter={enter}
        />
      ))}
    </ol>
  );
}

function StepRow({
  step,
  speed,
  index,
  first,
  last,
  enter,
}: {
  step: SetupStep;
  speed: number | null;
  index: number;
  first: boolean;
  last: boolean;
  enter: boolean;
}) {
  const active = step.state === "active";
  const waiting = step.state === "waiting";
  const share = step.total > 0 ? Math.min(1, step.done / step.total) : 0;
  const downloading = active && step.kind !== "check" && !step.stage;
  let side = "";
  if (step.kind !== "check" && step.total > 0) {
    side = downloading ? strings.bytesOf(sizeOfBytes(step.done), sizeOfBytes(step.total)) : sizeOfBytes(step.total);
    if (downloading && speed) side += ` · ${strings.perSecond(sizeOfBytes(speed))}`;
  }
  const label = strings.stepNames[step.kind];
  const failed = step.state === "failed";
  const quiet = failed ? "text-ink/80" : "text-muted"; // muted is too faint on band-deep
  return (
    <li
      className={"setup-step grid grid-cols-[2.5rem_minmax(0,1fr)]" + (enter ? " welcome-step" : "")}
      data-state={step.state}
      aria-current={active ? "step" : undefined}
      style={{ "--i": index, "--delay": `${index * 70}ms` } as CSSProperties}
    >
      <span className="setup-step-rule" data-first={first || undefined} data-last={last || undefined}>
        <span className="setup-step-mark">{step.state === "done" && <CheckIcon className="draw-in" />}</span>
        {active && <span className="setup-step-run" />}
      </span>
      <div className="min-w-0 pb-2 pl-2">
        <div className={"rounded-lg px-3 py-2.5 " + (active ? "bg-band" : failed ? "bg-band-deep" : "")}>
          <p className="flex flex-wrap items-baseline justify-between gap-x-4">
            <span className={"font-semibold" + (waiting ? " text-muted" : "")}>
              {label}
              {step.model && <span className={"font-normal " + quiet}> · {step.model}</span>}
              {/* the mark shows the state; say it too */}
              <span className="sr-only">{`, ${strings.stepStates[step.state]}`}</span>
            </span>
            {side && <span className={"text-[13px] leading-5 tabular-nums " + quiet}>{side}</span>}
          </p>
          <p className={"text-[13px] leading-5 " + quiet}>{strings.stepPurposes[step.kind]}</p>
          {downloading && (
            <span
              role="progressbar"
              aria-label={label}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={Math.round(share * 100)}
              className="mt-2.5 block h-1 overflow-hidden rounded-full bg-band-deep"
            >
              <span className="meter-fill block h-full w-full bg-rule" style={{ transform: `scaleX(${share})` }} />
            </span>
          )}
          {active && step.stage && (
            <p className="mt-1 text-[13px] leading-5 text-ink/80">{strings.stepStages[step.stage] ?? step.stage}</p>
          )}
          {active && step.kind === "check" && <p className="mt-1 text-[13px] leading-5 text-ink/80">{strings.checkStepHint}</p>}
        </div>
      </div>
    </li>
  );
}

function Row({
  id,
  title,
  last = false,
  children,
}: {
  id: string;
  title: string;
  last?: boolean;
  children: ReactNode;
}) {
  return (
    <li className="grid grid-cols-[2.5rem_minmax(0,1fr)]">
      <span className={"flex justify-center pt-[4px]" + (last ? "" : " on-rule")}>
        <span className="detent" />
      </span>
      <section aria-labelledby={id} className={"min-w-0 pl-2" + (last ? "" : " pb-9 short:pb-4 welcome:pb-4")}>
        <h2 id={id} className="caps text-[15px] leading-[18px] text-rule">
          {title}
        </h2>
        <div className="mt-3.5 short:mt-2 welcome:mt-2">{children}</div>
      </section>
    </li>
  );
}
