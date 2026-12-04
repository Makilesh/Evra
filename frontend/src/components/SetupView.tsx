import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import type { SetupCheck, SetupOption, SetupRun, SetupStep } from "@/bridge";
import { Banner } from "@/components/Banner";
import { CheckIcon, CloseIcon } from "@/components/icons";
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

type Phase = "choose" | "running" | "done" | "stopped" | "failed";

const TRANSCRIPTS = "transcripts";

const nameOf = (id: string) => strings.setupNames[id] ?? id;

/** A setup can be chosen when it fits on the disk and this PC runs it (transcripts always do). */
function usable(option: SetupOption): boolean {
  return option.fits_disk && (option.id === TRANSCRIPTS || option.runs_on !== null);
}

function phaseOf(run: SetupRun | null): Phase {
  if (run === null || run.state === "idle") return "choose";
  if (run.state === "running" || run.state === "stopping") return "running";
  return run.state;
}

// First-run setup: a short page on the same timed rule as Settings. It looks at the PC,
// suggests a setup, and downloads only after the owner chooses one; each download is a row on
// the rule with its own progress, and the check at the end says where notes will run.
export function SetupView({ setup, firstRun, onClose, onFinished }: SetupViewProps) {
  const { state, check: look } = setup;
  const phase = phaseOf(state.run);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => heading.current?.focus(), [phase]);
  // Look at the PC each time the choices show: as the page opens, and after a run, whose
  // downloads change what is left to download.
  useEffect(() => {
    if (phase === "choose") void look();
  }, [phase, look]);

  const run = state.run;
  const title =
    phase === "choose" ? strings.setupTitle : phase === "done" ? strings.setupDone : strings.settingUp(nameOf(run?.profile ?? ""));

  return (
    <div className="enter h-full overflow-y-auto">
      <div className="measure-pad px-[var(--gutter)] pt-[30px] pb-10">
        <header className="flex items-start justify-between gap-6">
          <h1
            ref={heading}
            tabIndex={-1}
            className="font-display text-[clamp(2.25rem,4.6vw,3.75rem)] leading-[0.95] font-extrabold text-balance outline-none"
          >
            {title}
          </h1>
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
        </header>
        {phase === "choose" ? (
          <Chooser setup={setup} firstRun={firstRun} />
        ) : run === null ? null : phase === "running" ? (
          <Running run={run} speed={state.speed} onStop={() => void setup.stop()} />
        ) : phase === "done" ? (
          <Finished run={run} firstRun={firstRun} onOpen={onFinished} onSwitch={(id) => void setup.start(id)} />
        ) : (
          <Ended
            run={run}
            firstRun={firstRun}
            onAgain={() => void setup.start(run.profile)}
            onChoose={setup.choose}
            onLater={() => void setup.skip()}
          />
        )}
      </div>
    </div>
  );
}

// --- choosing ------------------------------------------------------------------------------

function Chooser({ setup, firstRun }: { setup: Setup; firstRun: boolean }) {
  const { check, checking, checkFailed, refusal } = setup.state;
  const ids = useId();
  const [picked, setPicked] = useState("");
  // The suggestion is chosen first; a pick the latest look no longer offers goes back to it.
  const pickedOption = check?.options.find((one) => one.id === picked);
  const chosen = pickedOption && usable(pickedOption) ? picked : (check?.recommended ?? "");
  const option = check?.options.find((one) => one.id === chosen);
  const busy = checking && !check;

  return (
    <>
      <p className="mt-4 max-w-[36rem] text-ink/85">{strings.setupLead}</p>
      {checkFailed && (
        <div className="mt-5 max-w-[42rem]">
          <Banner
            message={strings.checkFailed}
            hint={strings.checkFailedHint}
            action={{ label: strings.tryAgain, onClick: () => void setup.check() }}
          />
        </div>
      )}
      <ol className="mt-8 max-w-[42rem]" aria-busy={busy}>
        <Row id={`${ids}-pc`} title={strings.setupThisPc}>
          {check ? <PcLine check={check} /> : <Skeleton lines={1} />}
        </Row>
        <Row id={`${ids}-choose`} title={strings.setupChoose}>
          {check ? (
            <Options labelledBy={`${ids}-choose`} check={check} chosen={chosen} onChoose={setPicked} />
          ) : (
            <Skeleton lines={4} tall />
          )}
        </Row>
        <Row id={`${ids}-engine`} title={strings.setupEngineHead} last>
          {check ? <EngineLine check={check} chosen={chosen} onCheck={() => void setup.check()} /> : <Skeleton lines={1} />}
        </Row>
      </ol>
      {refusal && (
        <div className="mt-5 max-w-[42rem]">
          <Banner message={strings.setupRefusals[refusal]} />
        </div>
      )}
      <div className="mt-6 flex flex-wrap items-center gap-3 pl-[3rem]">
        <button
          type="button"
          disabled={!option || !usable(option)}
          onClick={() => void setup.start(chosen)}
          className="rounded-lg bg-ink px-4 py-2 font-semibold text-pad hover:bg-ink/88 disabled:cursor-not-allowed disabled:bg-ink/40"
        >
          {strings.setUpChoice(nameOf(chosen || check?.recommended || ""))}
        </button>
        {firstRun && (
          <button
            type="button"
            onClick={() => void setup.skip()}
            className="h-8 rounded-lg px-1.5 text-[13px] font-medium text-muted hover:bg-band hover:text-ink"
          >
            {strings.setUpLater}
          </button>
        )}
      </div>
      <p className="mt-4 max-w-[36rem] pl-[3rem] text-[13px] leading-5 text-muted">{strings.setupFinePrint}</p>
    </>
  );
}

function PcLine({ check }: { check: SetupCheck }) {
  const { pc } = check;
  // Memory as sold: Windows reports a little less than the 16 or 32 GB on the box.
  const memory = Math.ceil(pc.ram_mb / 1024 / 2) * 2;
  const parts = [
    pc.gpu ? `${pc.gpu} (${Math.round(pc.gpu_mb / 1024)} GB)` : "No graphics card for AI",
    `${memory} GB memory`,
    `${size(pc.free_mb)} free`,
  ];
  return <p>{parts.join(" · ")}</p>;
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
  const name = useId();
  return (
    <div role="radiogroup" aria-labelledby={labelledBy} className="-mx-3 grid gap-1">
      {check.options.map((option) => {
        const canChoose = usable(option);
        const isChosen = option.id === chosen;
        return (
          <label
            key={option.id}
            className={
              "block rounded-[10px] px-3 py-2.5 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-rule " +
              (!canChoose ? "cursor-not-allowed" : isChosen ? "cursor-pointer bg-band-deep" : "cursor-pointer hover:bg-band")
            }
          >
            <input
              type="radio"
              name={name}
              value={option.id}
              checked={isChosen}
              disabled={!canChoose}
              onChange={() => onChoose(option.id)}
              className="sr-only"
            />
            <span className={"flex items-center gap-2 font-semibold" + (canChoose ? "" : " text-muted")}>
              {isChosen ? <CheckIcon /> : <span aria-hidden="true" className="size-4 shrink-0" />}
              {nameOf(option.id)}
              {option.id === check.recommended && (
                <span className="caps ml-1 text-[13px] leading-4 text-rule">{strings.suggested}</span>
              )}
            </span>
            <span className="mt-0.5 block pl-6 text-[13px] leading-5 text-muted">{where(option, check)}</span>
            <span className="block pl-6 text-[13px] leading-5 text-muted">{facts(option)}</span>
          </label>
        );
      })}
    </div>
  );
}

/** What the setup gives, then where it runs on this PC (or why it can't). */
function where(option: SetupOption, check: SetupCheck): string {
  if (option.id === TRANSCRIPTS) return strings.transcriptsWhere;
  const place = !check.engine.available
    ? strings.noEngineHere
    : option.runs_on === null
      ? strings.tooMuch
      : strings.setupWhere[option.runs_on];
  const blurb = strings.setupBlurbs[option.id];
  return blurb ? `${blurb} ${place}` : place;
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

// Grey blocks in the shape of what is coming: the PC's line, or the setups.
function Skeleton({ lines, tall = false }: { lines: number; tall?: boolean }) {
  return (
    <div aria-hidden="true" className="grid gap-2">
      <span className="sr-only">{strings.checkingPc}</span>
      {Array.from({ length: lines }, (_, index) => (
        <span key={index} className={"skeleton block rounded-[10px] bg-band" + (tall ? " h-[62px]" : " h-[20px] max-w-[28rem]")} />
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

function Running({ run, speed, onStop }: { run: SetupRun; speed: number | null; onStop: () => void }) {
  const { done, total } = totals(run);
  const left = speed && total > done ? (total - done) / speed : null;
  const stopping = run.state === "stopping";
  return (
    <>
      <p className="mt-4 text-ink/85 tabular-nums">
        {total > 0 && strings.bytesOf(sizeOfBytes(done), sizeOfBytes(total))}
        {left !== null && ` · ${strings.timeLeft(left)}`}
      </p>
      <Steps steps={run.steps} speed={speed} />
      <div className="mt-5 pl-[3rem]">
        <button
          type="button"
          onClick={onStop}
          disabled={stopping}
          className="rounded-lg bg-band px-4 py-2 font-semibold text-ink hover:bg-band-deep disabled:cursor-not-allowed disabled:text-muted"
        >
          {stopping ? strings.stoppingSetup : strings.stopSetup}
        </button>
      </div>
    </>
  );
}

function Finished({
  run,
  firstRun,
  onOpen,
  onSwitch,
}: {
  run: SetupRun;
  firstRun: boolean;
  onOpen: () => void;
  onSwitch: (id: string) => void;
}) {
  const place = run.result.notes?.place;
  const lead = run.profile === TRANSCRIPTS ? strings.setupDoneTranscripts : strings.setupDoneWhere[place ?? "gpu"];
  const lighter = run.result.lighter;
  return (
    <>
      <p className="mt-4 max-w-[36rem] text-ink/85">{lead}</p>
      <Steps steps={run.steps} speed={null} />
      {lighter && (
        <div className="mt-5 max-w-[42rem]">
          <Banner
            message={strings.lighterOffer(nameOf(lighter))}
            action={{ label: strings.switchTo(nameOf(lighter)), onClick: () => onSwitch(lighter) }}
          />
        </div>
      )}
      <div className="mt-6 pl-[3rem]">
        <button type="button" onClick={onOpen} className="rounded-lg bg-ink px-4 py-2 font-semibold text-pad hover:bg-ink/88">
          {firstRun ? strings.openApp : strings.setupFinished}
        </button>
      </div>
    </>
  );
}

function Ended({
  run,
  firstRun,
  onAgain,
  onChoose,
  onLater,
}: {
  run: SetupRun;
  firstRun: boolean;
  onAgain: () => void;
  onChoose: () => void;
  onLater: () => void;
}) {
  const failed = run.state === "failed";
  return (
    <>
      <div className="mt-5 max-w-[42rem]">
        {failed ? (
          <Banner
            message={strings.setupFailures[run.failure ?? "error"]}
            action={{ label: strings.tryAgain, onClick: onAgain }}
          />
        ) : (
          <Banner message={strings.setupStopped} hint={strings.setupStoppedHint} action={{ label: strings.resume, onClick: onAgain }} />
        )}
      </div>
      <Steps steps={run.steps} speed={null} />
      <div className="mt-5 flex flex-wrap items-center gap-3 pl-[3rem]">
        <button
          type="button"
          onClick={onChoose}
          className="h-8 rounded-lg px-1.5 text-[13px] font-medium text-muted hover:bg-band hover:text-ink"
        >
          {strings.chooseAnother}
        </button>
        {firstRun && (
          <button
            type="button"
            onClick={onLater}
            className="h-8 rounded-lg px-1.5 text-[13px] font-medium text-muted hover:bg-band hover:text-ink"
          >
            {strings.setUpLater}
          </button>
        )}
      </div>
    </>
  );
}

function Steps({ steps, speed }: { steps: SetupStep[]; speed: number | null }) {
  return (
    <ol className="mt-8 max-w-[42rem]">
      {steps.map((step, index) => (
        <StepRow key={step.id} step={step} speed={step.state === "active" ? speed : null} last={index === steps.length - 1} />
      ))}
    </ol>
  );
}

function StepRow({ step, speed, last }: { step: SetupStep; speed: number | null; last: boolean }) {
  const active = step.state === "active";
  const share = step.total > 0 ? Math.min(1, step.done / step.total) : 0;
  const downloading = active && step.kind !== "check" && !step.stage;
  let side = "";
  if (step.kind !== "check" && step.total > 0) {
    side = downloading ? strings.bytesOf(sizeOfBytes(step.done), sizeOfBytes(step.total)) : sizeOfBytes(step.total);
    if (downloading && speed) side += ` · ${strings.perSecond(sizeOfBytes(speed))}`;
  }
  const label = strings.stepNames[step.kind];
  return (
    <li className="grid grid-cols-[2.5rem_minmax(0,1fr)]" data-state={step.state}>
      <span className={"flex justify-center pt-[13px]" + (last ? "" : " on-rule")}>
        {step.state === "done" ? (
          <span className="flex size-4 items-center justify-center bg-pad text-rule">
            <CheckIcon />
          </span>
        ) : (
          <span className={"detent" + (step.state === "waiting" ? " opacity-40" : "")} />
        )}
      </span>
      <div className="min-w-0 pb-2 pl-2">
        <div
          className={
            "rounded-[10px] px-3 py-2.5 " + (active ? "bg-band" : step.state === "failed" ? "bg-band-deep" : "")
          }
        >
          <p className="flex flex-wrap items-baseline justify-between gap-x-4">
            <span className={"font-semibold" + (step.state === "waiting" ? " text-muted" : "")}>
              {label}
              {step.model && <span className="font-normal text-muted"> · {step.model}</span>}
            </span>
            {side && <span className="text-[13px] leading-5 text-muted tabular-nums">{side}</span>}
          </p>
          {downloading && (
            <span
              role="progressbar"
              aria-label={label}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={Math.round(share * 100)}
              className="mt-2 block h-1 overflow-hidden rounded-full bg-band-deep"
            >
              <span className="meter-fill block h-full w-full bg-rule" style={{ transform: `scaleX(${share})` }} />
            </span>
          )}
          {active && step.stage && (
            <p className="mt-1 text-[13px] leading-5 text-muted">{strings.stepStages[step.stage] ?? step.stage}</p>
          )}
          {active && step.kind === "check" && <p className="mt-1 text-[13px] leading-5 text-muted">{strings.checkStepHint}</p>}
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
      <section aria-labelledby={id} className={"min-w-0 pl-2" + (last ? "" : " pb-9")}>
        <h2 id={id} className="caps text-[15px] leading-[18px] text-rule">
          {title}
        </h2>
        <div className="mt-3">{children}</div>
      </section>
    </li>
  );
}
