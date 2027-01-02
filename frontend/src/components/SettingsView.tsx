import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { type EngineKind, type NoteModels, notesOff, type SettingsInfo, type SetupRun, type Theme } from "@/bridge";
import { Banner } from "@/components/Banner";
import { CheckIcon, ChevronIcon, CloseIcon } from "@/components/icons";
import { TalkSettings } from "@/components/TalkSettings";
import { OWNER_NAME_MAX, tidyName } from "@/ownerName";
import { sizeOfBytes, strings } from "@/strings";
import { useVoices } from "@/useVoices";

interface SettingsViewProps {
  appName: string;
  settings: SettingsInfo;
  /** null while Ollama is being asked. */
  noteModels: NoteModels | null;
  error: string;
  onTheme: (theme: Theme) => void;
  /** What Evra calls the owner, already tidied; "" for no name. */
  onOwnerName: (name: string) => void;
  onWebAnswers: (on: boolean) => void;
  onReminders: (change: { remind_at?: string; in_tray?: boolean; with_windows?: boolean }) => void;
  onNoteModel: (model: string) => void;
  /** Must be stable: it runs once each time the page opens. */
  onLoadModels: () => void;
  onOpenFolder: () => Promise<boolean>;
  /** The setup run going on or ended unfinished; null when there is none to show. */
  setupRun: SetupRun | null;
  /** Opens the setup page: at the run when there is one, else at the choices. */
  onOpenSetup: () => void;
  onClose: () => void;
}

const THEMES: Theme[] = ["light", "dark", "system"];

// Settings: a short page on the same timed rule as the note, one detent per setting.
// Every change applies at once; there is no Save button.
export function SettingsView({
  appName,
  settings,
  noteModels,
  error,
  onTheme,
  onOwnerName,
  onWebAnswers,
  onReminders,
  onNoteModel,
  onLoadModels,
  onOpenFolder,
  setupRun,
  onOpenSetup,
  onClose,
}: SettingsViewProps) {
  const heading = useRef<HTMLHeadingElement>(null);
  const ids = useId();
  const voices = useVoices(); // here, so leaving the page in any way stops a voice being heard
  const problem = error || (voices.notSaved ? strings.settingNotSaved : "");
  useEffect(() => heading.current?.focus(), []);
  useEffect(() => {
    onLoadModels();
  }, [onLoadModels]);

  return (
    <div className="enter h-full overflow-y-auto">
      <div className="measure-pad px-[var(--gutter)] pt-[30px] pb-10">
        <header className="flex items-start justify-between gap-6">
          <h1
            ref={heading}
            tabIndex={-1}
            className="font-display text-[clamp(2.25rem,4.6vw,3.75rem)] leading-[0.95] font-extrabold outline-none"
          >
            {strings.settings}
          </h1>
          <button
            type="button"
            aria-label={strings.closeSettings}
            title={strings.closeHint}
            onClick={onClose}
            className="mt-[0.15em] inline-flex size-8 shrink-0 items-center justify-center rounded-lg text-muted transition-colors hover:bg-band hover:text-ink"
          >
            <CloseIcon />
          </button>
        </header>

        {problem && (
          <div className="mt-5 max-w-[42rem]">
            <Banner message={problem} />
          </div>
        )}

        <ol className="mt-8 max-w-[42rem]">
          <Row id={`${ids}-name`} title={strings.yourName} help={strings.yourNameHelp}>
            <NameField labelledBy={`${ids}-name`} name={settings.owner_name} onSave={onOwnerName} />
          </Row>
          <Row id={`${ids}-theme`} title={strings.theme} help={strings.themeHelp}>
            <ThemePicker labelledBy={`${ids}-theme`} theme={settings.theme} onTheme={onTheme} />
          </Row>
          <Row id={`${ids}-ai`} title={strings.aiModels} help={strings.aiModelsHelp}>
            <AiModels settings={settings} run={setupRun} onOpenSetup={onOpenSetup} />
          </Row>
          {!notesOff(settings) && ( // with no AI model set up, there's no model to choose
            <Row id={`${ids}-model`} title={strings.noteModel} help={strings.noteModelHelp}>
              <ModelPicker
                labelledBy={`${ids}-model`}
                engine={settings.engine}
                current={settings.note_model}
                recommended={settings.default_note_model}
                noteModels={noteModels}
                onNoteModel={onNoteModel}
                onCheckAgain={onLoadModels}
              />
            </Row>
          )}
          <Row id={`${ids}-web`} title={strings.webAnswers} help={strings.webAnswersHelp}>
            <Switch labelledBy={`${ids}-web`} on={settings.web_answers} onChange={onWebAnswers} />
          </Row>
          {voices.state && !notesOff(settings) && (
            <Row id={`${ids}-talk`} title={strings.talk} help={strings.talkHelp}>
              <TalkSettings state={voices.state} voices={voices} />
            </Row>
          )}
          <Row id={`${ids}-reminders`} title={strings.reminders} help={strings.remindersHelp}>
            <div className="flex flex-col gap-3">
              <label className="flex flex-wrap items-center gap-3">
                {strings.reminderTime}
                <input
                  type="time"
                  key={settings.remind_at}
                  defaultValue={settings.remind_at}
                  // as it is left: a time half typed is not saved
                  onBlur={(event) => {
                    const { value } = event.target;
                    if (value && value !== settings.remind_at) onReminders({ remind_at: value });
                  }}
                  className="rounded-lg bg-band px-2 py-1 tabular-nums"
                />
              </label>
              <div>
                <p id={`${ids}-tray`}>{strings.keepInTray}</p>
                <Switch labelledBy={`${ids}-tray`} on={settings.in_tray} onChange={(on) => onReminders({ in_tray: on })} />
              </div>
              <div>
                <p id={`${ids}-windows`}>{strings.startWithWindows}</p>
                <Switch labelledBy={`${ids}-windows`} on={settings.with_windows} onChange={(on) => onReminders({ with_windows: on })} />
              </div>
            </div>
          </Row>
          <Row id={`${ids}-folder`} title={strings.meetingsFolder} help={strings.meetingsFolderHelp}>
            <Folder path={settings.data_dir} onOpenFolder={onOpenFolder} />
          </Row>
          <Row id={`${ids}-about`} title={strings.about} help={strings.aboutHelp} last>
            <p>{strings.appVersion(appName, settings.version)}</p>
            {voices.state?.ready && (
              <ul className="mt-2 max-w-[36rem] text-[13px] leading-5 text-muted">
                {voices.state.credits.map((credit) => (
                  <li key={credit}>{credit}</li>
                ))}
              </ul>
            )}
          </Row>
        </ol>
      </div>
    </div>
  );
}

// A real switch: a button with aria-checked, reachable by keyboard, filled when on.
function Switch({ labelledBy, on, onChange }: { labelledBy: string; on: boolean; onChange: (on: boolean) => void }) {
  return (
    <div className="flex items-center gap-3">
      <button
        type="button"
        role="switch"
        aria-checked={on}
        aria-labelledby={labelledBy}
        onClick={() => onChange(!on)}
        className={
          "relative h-6 w-11 shrink-0 rounded-full transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-rule " +
          (on ? "bg-ink" : "bg-band-deep")
        }
      >
        <span
          aria-hidden="true"
          className={
            "absolute top-0.5 left-0.5 size-5 rounded-full bg-pad transition-transform " + (on ? "translate-x-5" : "")
          }
        />
      </button>
      <span aria-hidden="true" className="font-semibold">
        {on ? strings.switchOn : strings.switchOff}
      </span>
    </div>
  );
}

function Row({
  id,
  title,
  help,
  last = false,
  children,
}: {
  id: string;
  title: string;
  help?: string;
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
        {help && <p className="mt-1 max-w-[36rem] text-[13px] leading-5 text-muted">{help}</p>}
        <div className="mt-3">{children}</div>
      </section>
    </li>
  );
}

// The name in a band well, saved as the owner leaves it (or presses Enter); Escape puts the
// saved name back, and a second Escape closes Settings.
function NameField({ labelledBy, name, onSave }: { labelledBy: string; name: string; onSave: (name: string) => void }) {
  const [draft, setDraft] = useState(name);
  const [saved, setSaved] = useState(name);
  if (name !== saved) {
    // saved, here or on the welcome card: the field shows it
    setSaved(name);
    setDraft(name);
  }
  const save = () => {
    const tidy = tidyName(draft);
    setDraft(tidy);
    if (tidy !== name) onSave(tidy);
  };
  return (
    <input
      aria-labelledby={labelledBy}
      value={draft}
      maxLength={OWNER_NAME_MAX}
      placeholder={strings.namePlaceholder}
      autoComplete="off"
      spellCheck={false}
      onChange={(event) => setDraft(event.target.value)}
      onBlur={save}
      onKeyDown={(event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          save();
        } else if (event.key === "Escape" && draft !== name) {
          event.stopPropagation(); // this Escape puts the name back; the next one closes Settings
          setDraft(name);
        }
      }}
      className="h-10 w-full max-w-[22rem] rounded-[10px] bg-band px-3 text-ink placeholder:text-muted"
    />
  );
}

export function ThemePicker({ labelledBy, theme, onTheme }: { labelledBy: string; theme: Theme; onTheme: (t: Theme) => void }) {
  const name = useId();
  return (
    <div role="radiogroup" aria-labelledby={labelledBy} className="-m-2 flex flex-wrap gap-2">
      {THEMES.map((option) => {
        const chosen = option === theme;
        // The chosen option fills band-deep (state is a filled area, never an outline).
        return (
          <label
            key={option}
            className={
              "cursor-pointer rounded-[14px] p-2 pb-2.5 transition-colors has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-rule " +
              (chosen ? "bg-band-deep" : "hover:bg-band")
            }
          >
            <input
              type="radio"
              name={name}
              value={option}
              checked={chosen}
              onChange={() => onTheme(option)}
              className="sr-only"
            />
            <ThemePreview theme={option} />
            <span className="mt-2 flex items-center gap-1.5 px-0.5 font-semibold">
              {chosen ? <CheckIcon /> : <span aria-hidden="true" className="size-4" />}
              {strings.themeNames[option]}
            </span>
          </label>
        );
      })}
    </div>
  );
}

// Match Windows shows both looks, split on a diagonal.
function ThemePreview({ theme }: { theme: Theme }) {
  if (theme !== "system") return <MiniWindow scope={theme} />;
  return (
    <span aria-hidden="true" className="relative block h-[78px] w-[138px]">
      <MiniWindow scope="light" />
      <span className="absolute inset-0 [clip-path:polygon(60%_0,100%_0,100%_100%,40%_100%)]">
        <MiniWindow scope="dark" />
      </span>
    </span>
  );
}

// The window in miniature, drawn in that theme's own tokens: the chipboard rail with Record,
// then the pad with a title, the timed rule and a point on a band.
function MiniWindow({ scope }: { scope: "light" | "dark" }) {
  return (
    <span
      aria-hidden="true"
      className={`${scope} flex h-[78px] w-[138px] overflow-hidden rounded-[9px] border border-ink/15 bg-pad`}
    >
      <span className="flex w-[36px] shrink-0 flex-col gap-[5px] bg-chip px-[6px] pt-[7px]">
        <span className="h-[5px] w-[15px] rounded-[2px] bg-ink" />
        <span className="flex h-[11px] items-center rounded-[3px] bg-ink pl-[3px]">
          <span className="size-[5px] rounded-full bg-rec" />
        </span>
        <span className="h-[3px] w-[20px] rounded-[2px] bg-chip-ink/60" />
        <span className="h-[3px] w-[15px] rounded-[2px] bg-chip-ink/60" />
      </span>
      <span className="relative min-w-0 flex-1">
        <span className="absolute top-[8px] left-[8px] h-[7px] w-[52px] rounded-[2px] bg-ink" />
        <span className="absolute inset-x-[4px] top-[42px] h-[13px] rounded-[3px] bg-band" />
        <span className="absolute top-[24px] bottom-0 left-[54px] w-[2px] bg-rule" />
        <span className="absolute top-[27px] left-[52px] size-[6px] bg-rule" />
        <span className="absolute top-[37px] left-[8px] h-[3px] w-[36px] rounded-[2px] bg-ink/85" />
        <span className="absolute top-[47px] left-[8px] h-[3px] w-[30px] rounded-[2px] bg-ink/85" />
        <span className="absolute top-[37px] left-[64px] h-[3px] w-[28px] rounded-[2px] bg-muted/70" />
        <span className="absolute top-[47px] left-[64px] h-[3px] w-[22px] rounded-[2px] bg-muted/70" />
      </span>
    </span>
  );
}

// What is set up, or the run setting it up, and the way to the setup page.
function AiModels({ settings, run, onOpenSetup }: { settings: SettingsInfo; run: SetupRun | null; onOpenSetup: () => void }) {
  const profile = settings.setup_profile;
  const name = strings.setupNames[run?.profile ?? profile];
  let line: string;
  let action: string;
  if (run && (run.state === "running" || run.state === "stopping")) {
    const downloads = run.steps.filter((step) => step.kind !== "check");
    const done = downloads.reduce((sum, step) => sum + Math.min(step.done, step.total || step.done), 0);
    const total = downloads.reduce((sum, step) => sum + step.total, 0);
    line = strings.aiSetupRunning(name ?? run.profile);
    if (total > 0) line += ` ${strings.bytesOf(sizeOfBytes(done), sizeOfBytes(total))}`;
    action = strings.showSetup;
  } else if (run) {
    line = run.state === "stopped" ? strings.setupStopped : strings.setupFailures[run.failure ?? "error"];
    action = strings.showSetup;
  } else if (profile === "later") {
    line = strings.aiNotSetUp;
    action = strings.setUpAi;
  } else if (profile === "transcripts") {
    line = strings.aiTranscriptsOnly;
    action = strings.setUpAi;
  } else {
    line = name ? strings.aiSetupNamed(name, settings.note_model) : settings.note_model;
    action = strings.changeSetup;
  }
  const setUp = !notesOff(settings);
  return (
    <>
      <p>{line}</p>
      {setUp && !run && <p className="mt-1 text-[13px] leading-5 text-muted">{strings.aiEngine(settings.engine)}</p>}
      <button
        type="button"
        onClick={onOpenSetup}
        className="mt-3 rounded-lg bg-band px-3 py-1.5 font-semibold text-ink hover:bg-band-deep"
      >
        {action}
      </button>
    </>
  );
}

function ModelPicker({
  labelledBy,
  engine,
  current,
  recommended,
  noteModels,
  onNoteModel,
  onCheckAgain,
}: {
  labelledBy: string;
  engine: EngineKind;
  current: string;
  recommended: string;
  noteModels: NoteModels | null;
  onNoteModel: (model: string) => void;
  onCheckAgain: () => void;
}) {
  const listed = noteModels?.ok ? noteModels.models : [];
  const options = listed.includes(current) ? listed : [current, ...listed];
  return (
    <>
      <div className="relative max-w-[22rem]">
        <select
          aria-labelledby={labelledBy}
          value={current}
          disabled={listed.length === 0}
          onChange={(event) => onNoteModel(event.target.value)}
          className="h-10 w-full appearance-none truncate rounded-[10px] bg-band pr-9 pl-3 text-ink disabled:cursor-not-allowed disabled:bg-band/50 disabled:text-muted"
        >
          {options.map((model) => (
            <option key={model} value={model}>
              {model === recommended ? strings.recommended(model) : model}
            </option>
          ))}
        </select>
        <ChevronIcon className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 text-muted" />
      </div>
      {noteModels === null ? (
        <p className="mt-2 text-[13px] leading-5 text-muted">{strings.findingModels}</p>
      ) : !noteModels.ok ? (
        <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] leading-5 text-muted">
          {engine === "managed" ? strings.engineQuiet : strings.ollamaQuiet}
          <button
            type="button"
            onClick={onCheckAgain}
            className="rounded-md font-semibold text-ink underline decoration-rule underline-offset-[3px] hover:decoration-2"
          >
            {strings.checkAgain}
          </button>
        </p>
      ) : (
        !listed.includes(current) && (
          <p className="mt-2 text-[13px] leading-5 text-muted">
            {engine === "managed" ? (
              strings.modelNotDownloaded(current)
            ) : (
              <>
                {strings.modelMissing(current)} <span className="whitespace-nowrap">{strings.pullCommand(current)}</span>
              </>
            )}
          </p>
        )
      )}
    </>
  );
}

function Folder({ path, onOpenFolder }: { path: string; onOpenFolder: () => Promise<boolean> }) {
  const [failed, setFailed] = useState(false);
  return (
    <>
      <p className="[overflow-wrap:anywhere]">{path}</p>
      <button
        type="button"
        onClick={async () => setFailed(!(await onOpenFolder()))}
        className="mt-3 inline-flex h-9 items-center rounded-lg bg-band px-3 text-[13px] leading-5 font-semibold transition-colors hover:bg-band-deep"
      >
        {strings.openFolder}
      </button>
      {failed && (
        <p role="alert" className="mt-2 text-[13px] leading-5 text-muted">
          {strings.folderNotOpened}
        </p>
      )}
    </>
  );
}
