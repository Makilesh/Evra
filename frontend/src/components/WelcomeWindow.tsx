import { type CSSProperties, useCallback, useEffect, useId, useRef, useState } from "react";
import { getApi, onEvent, type EvraApi, type MicCheckReply, type MicList, type Theme } from "@/bridge";
import { Banner } from "@/components/Banner";
import { CheckIcon, ChevronIcon, CloseIcon, MinimizeIcon } from "@/components/icons";
import { ThemePicker } from "@/components/SettingsView";
import { Frame, GoButton, JourneyRail, QuietButton, SetupPage, type WelcomeFrame } from "@/components/SetupView";
import { OWNER_NAME_MAX, tidyName } from "@/ownerName";
import { phaseOf, reached } from "@/setupPhase";
import { strings } from "@/strings";
import { applyTheme, initialTheme } from "@/theme";
import { useSetup } from "@/useSetup";

type Stage = "name" | "mic" | "setup";
type Cover = "shown" | "lifting" | "gone";

/** The cover lifts over 720ms; past this it is taken away anyway, as if it had. */
const LIFT_MS = 900;
const noop = () => undefined;

// The welcome window (DESIGN.md, Welcome window). On first run it opens instead of the main
// window, smaller and without Windows' frame, as other apps' first windows do. Its cover comes
// first; lifted, the sheets under it ask the owner's name and theme, check the microphone and set
// up the AI, with the rail tracking the way. Its end opens the main window, which closes this one.
export function WelcomeWindow() {
  const setup = useSetup();
  const [cover, setCover] = useState<Cover>("shown");
  const [stage, setStage] = useState<Stage>("name");
  const [bridgeDown, setBridgeDown] = useState(false);
  const [savedName, setSavedName] = useState("");
  const [theme, setTheme] = useState<Theme>(initialTheme);
  const [opening, setOpening] = useState(false);
  const [openFailed, setOpenFailed] = useState(false);

  useEffect(() => {
    let alive = true;
    getApi()
      .then((api) => api.get_settings())
      .then((info) => {
        if (!alive) return;
        setSavedName(info.owner_name);
        setTheme(info.theme);
      })
      .catch(() => {
        if (alive) setBridgeDown(true);
      });
    return () => {
      alive = false;
    };
  }, []);

  // Python could not open the main window: this one stays, and says so.
  useEffect(
    () =>
      onEvent("window.failed", () => {
        setOpening(false);
        setOpenFailed(true);
      }),
    [],
  );

  const openApp = useCallback(async () => {
    setOpening(true);
    setOpenFailed(false);
    let ok = false;
    try {
      ok = (await (await getApi()).open_app()).ok;
    } catch {
      // said below
    }
    if (!ok) {
      setOpening(false);
      setOpenFailed(true);
    }
  }, []);

  const lifted = useCallback(() => setCover("gone"), []);
  const begin = () => {
    void setup.check(); // look at the PC while the owner names themselves: the choices are ready sooner
    const still = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    setCover(still ? "gone" : "lifting");
  };

  const changeTheme = (next: Theme) => {
    applyTheme(next);
    setTheme(next);
    void getApi()
      .then((api) => api.set_theme(next))
      .catch(() => undefined); // it applies here; the main window opens in the theme it last saved
  };

  // Set up later opens the app at once: nothing is left for this window to do.
  const welcomeSetup = {
    ...setup,
    skip: async () => {
      const ok = await setup.skip();
      if (ok) await openApp();
      return ok;
    },
  };

  if (bridgeDown) {
    return (
      <main className="pywebview-drag-region grid h-full place-items-center bg-chip p-10">
        <div className="w-full max-w-xl">
          <Banner message={strings.bridgeDown} hint={strings.closeWithKeys} />
        </div>
      </main>
    );
  }

  const phase = phaseOf(setup.state.run);
  const at =
    stage === "name" ? 0 : stage === "mic" ? 1 : 2 + reached(phase, setup.state.run, setup.state.check !== null);
  const welcome: WelcomeFrame = {
    name: savedName,
    onBack: () => setStage("mic"),
    opening,
    notice: openFailed ? (
      <Banner
        message={strings.appNotOpened}
        hint={strings.appNotOpenedHint}
        action={{ label: strings.tryAgain, onClick: () => void openApp() }}
      />
    ) : null,
  };

  return (
    <div className="relative h-full">
      {cover !== "shown" && (
        <div className="grid h-full grid-cols-[var(--rail-w)_minmax(0,1fr)]">
          <JourneyRail
            steps={strings.welcomeJourney}
            at={at}
            live={stage === "setup" && phase === "running"}
            stalled={stage === "setup" && (phase === "stopped" || phase === "failed")}
            finePrint={stage === "setup" ? strings.setupFinePrint : ""}
            dragged
          />
          <main className="relative min-h-0 min-w-0 bg-pad">
            {/* the pad's top edge drags the window, as a title bar would */}
            <div aria-hidden="true" className="pywebview-drag-region absolute inset-x-0 top-0 z-[5] h-10" />
            {stage === "name" ? (
              <NameStage
                saved={savedName}
                theme={theme}
                onTheme={changeTheme}
                welcome={welcome}
                onDone={(name) => {
                  setSavedName(name);
                  setStage("mic");
                }}
              />
            ) : stage === "mic" ? (
              <MicStage welcome={welcome} onBack={() => setStage("name")} onDone={() => setStage("setup")} />
            ) : (
              <SetupPage
                setup={welcomeSetup}
                firstRun
                onClose={noop}
                onFinished={() => void openApp()}
                welcome={welcome}
              />
            )}
          </main>
        </div>
      )}
      {cover !== "gone" && <WelcomeCover lifting={cover === "lifting"} onBegin={begin} onLifted={lifted} />}
      <WindowControls onCover={cover !== "gone"} />
    </div>
  );
}

// --- the window's own buttons: it has no frame of Windows' ---------------------------------------

function WindowControls({ onCover }: { onCover: boolean }) {
  // On the cover the rail's colours; on the pad, the pad's. Never red: red is recording.
  const look = onCover ? "text-chip-ink hover:bg-chip-well" : "text-muted hover:bg-band";
  const button = `inline-flex size-8 items-center justify-center rounded-lg transition-colors hover:text-ink ${look}`;
  const call = (what: "minimize_window" | "close_window") =>
    void getApi()
      .then((api) => api[what]())
      .catch(() => undefined);
  return (
    // a press here is a click, never the start of a drag
    <div className="absolute top-2 right-2 z-20 flex gap-1" onMouseDown={(event) => event.stopPropagation()}>
      <button
        type="button"
        aria-label={strings.windowMinimize}
        title={strings.windowMinimize}
        onClick={() => call("minimize_window")}
        className={button}
      >
        <MinimizeIcon />
      </button>
      <button
        type="button"
        aria-label={strings.windowClose}
        title={strings.windowClose}
        onClick={() => call("close_window")}
        className={button}
      >
        <CloseIcon />
      </button>
    </div>
  );
}

// --- the cover --------------------------------------------------------------------------------

// The steno pad's cover, in the rail's green, with the rule down it: the app's name on one side,
// the way through on the other, as a point and its quote sit across the rule. Get started lifts
// it over the top, as a top-bound pad's cover goes, and the first sheet is under it.
function WelcomeCover({ lifting, onBegin, onLifted }: { lifting: boolean; onBegin: () => void; onLifted: () => void }) {
  const ids = useId();
  const go = useRef<HTMLButtonElement>(null);
  useEffect(() => go.current?.focus(), []);
  useEffect(() => {
    if (!lifting) return;
    const timer = window.setTimeout(onLifted, LIFT_MS);
    return () => window.clearTimeout(timer);
  }, [lifting, onLifted]);
  return (
    <section
      aria-labelledby={`${ids}-name`}
      inert={lifting}
      data-lifting={lifting || undefined}
      onAnimationEnd={(event) => {
        if (event.target === event.currentTarget && event.animationName === "cover-lift") onLifted();
      }}
      className="welcome-cover pywebview-drag-region"
    >
      <span className="cover-rule" aria-hidden="true" />
      <div className="cover-name">
        <h1 id={`${ids}-name`} className="font-display text-[7.5rem] leading-[0.8] font-extrabold">
          {strings.appName}
        </h1>
        <p className="mt-4 text-chip-ink">{strings.claim}</p>
      </div>
      <div className="cover-plan">
        <p className="welcome-step max-w-[25rem] text-ink/85">{strings.coverLead}</p>
        <ol className="mt-6">
          {strings.coverSteps.map((step, index) => (
            <li
              key={step}
              className="welcome-step relative pb-4 font-semibold"
              style={{ "--i": index + 1 } as CSSProperties}
            >
              <span aria-hidden="true" className="detent" />
              {step}
            </li>
          ))}
        </ol>
        {/* a press on the button is a click, never the start of a drag */}
        <div
          className="welcome-step mt-5"
          style={{ "--i": strings.coverSteps.length + 1 } as CSSProperties}
          onMouseDown={(event) => event.stopPropagation()}
        >
          <GoButton ref={go} label={strings.getStarted} onClick={onBegin} />
        </div>
      </div>
    </section>
  );
}

// --- your name --------------------------------------------------------------------------------

function NameStage({
  saved,
  theme,
  onTheme,
  welcome,
  onDone,
}: {
  saved: string;
  theme: Theme;
  onTheme: (theme: Theme) => void;
  welcome: WelcomeFrame;
  onDone: (name: string) => void;
}) {
  const ids = useId();
  const field = useRef<HTMLInputElement>(null);
  const [draft, setDraft] = useState(saved);
  const [shown, setShown] = useState(saved);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  if (saved !== shown) {
    // the saved name came in after the page opened: it fills the field unless something was typed
    setShown(saved);
    if (draft === shown) setDraft(saved);
  }
  useEffect(() => field.current?.focus(), []); // after the frame's heading: typing goes to the name

  const next = async () => {
    if (saving) return;
    const name = tidyName(draft);
    setSaving(true);
    setFailed(false);
    let ok = false;
    try {
      ok = (await (await getApi()).set_owner_name(name)).ok;
    } catch {
      // said below
    }
    setSaving(false);
    if (ok) onDone(name);
    else setFailed(true);
  };

  const actions = <GoButton label={strings.continueOn} disabled={saving} onClick={() => void next()} />;
  return (
    <Frame
      title={strings.nameTitle}
      titleId={`${ids}-title`}
      actions={actions}
      firstRun
      onClose={noop}
      welcome={welcome}
    >
      <input
        ref={field}
        aria-labelledby={`${ids}-title`}
        aria-describedby={`${ids}-help`}
        aria-invalid={failed || undefined}
        value={draft}
        maxLength={OWNER_NAME_MAX}
        placeholder={strings.namePlaceholder}
        autoComplete="off"
        spellCheck={false}
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.repeat) {
            event.preventDefault();
            void next();
          }
        }}
        className="name-field mt-7 block w-full max-w-[34rem]"
      />
      <p id={`${ids}-help`} aria-live="polite" className="mt-2 text-[13px] leading-5 text-muted">
        {failed ? strings.ownNameNotSaved : strings.nameHelp}
      </p>
      <section aria-labelledby={`${ids}-theme`} className="mt-10">
        <h2 id={`${ids}-theme`} className="caps text-[15px] leading-[18px] text-rule">
          {strings.theme}
        </h2>
        <p className="mt-1 text-[13px] leading-5 text-muted">{strings.themeHelp}</p>
        <div className="mt-3">
          <ThemePicker labelledBy={`${ids}-theme`} theme={theme} onTheme={onTheme} />
        </div>
      </section>
    </Frame>
  );
}

// --- your microphone ----------------------------------------------------------------------------

/** The meter's squares: as many as fit the sheet at the detent's size and spacing. */
const SQUARES = 28;
/** A voice, not the room: the level a word gives on a working microphone… */
const SPEECH = 0.4;
/** …for this many looks (about a quarter of a second) before Evra says it hears you. */
const SPEECH_LOOKS = 4;
/** Below this the microphone gives nothing at all: muted, or Windows keeps it from desktop apps. */
const NOTHING = 0.05;
const NOTHING_AFTER_MS = 6_000;

function MicStage({ welcome, onBack, onDone }: { welcome: WelcomeFrame; onBack: () => void; onDone: () => void }) {
  const ids = useId();
  const [mics, setMics] = useState<MicList | null>(null);
  const [chosen, setChosen] = useState<string | null>(null); // null until the list is in
  const [failure, setFailure] = useState<MicCheckReply | null>(null);
  const [shown, setShown] = useState(0);
  const [heard, setHeard] = useState(false);
  const [nothing, setNothing] = useState(false);
  const loudLooks = useRef(0);
  const loudest = useRef(0);

  // Python answers each call on a thread of its own, so these go one after another: a stop is
  // never overtaken by the check it ends, which would leave the microphone open through setup.
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const inTurn = useCallback(<T,>(call: (api: EvraApi) => Promise<T>): Promise<T> => {
    const next = queue.current.then(async () => call(await getApi()));
    queue.current = next.catch(() => undefined);
    return next;
  }, []);

  // The list first: listing the devices again closes open streams, so it comes before the check.
  useEffect(() => {
    let alive = true;
    getApi()
      .then((api) => api.list_mics())
      .then((list) => {
        if (!alive) return;
        setMics(list);
        setChosen(list.chosen);
      })
      .catch(() => {
        if (!alive) return;
        setMics({ default: "", mics: [], chosen: "" });
        setChosen("");
      });
    return () => {
      alive = false;
    };
  }, []);

  // Measure the chosen microphone; another choice measures that one instead.
  useEffect(() => {
    if (chosen === null) return;
    let alive = true;
    inTurn((api) => api.check_mic(chosen))
      .then((reply) => {
        if (alive && !reply.ok) setFailure(reply);
      })
      .catch(() => {
        if (alive) setFailure({ ok: false, reason: "mic" });
      });
    const timer = window.setTimeout(() => {
      if (alive && loudest.current < NOTHING) setNothing(true);
    }, NOTHING_AFTER_MS);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [chosen, inTurn]);

  // The check ends with the page: the microphone is let go.
  useEffect(() => () => void inTurn((api) => api.stop_mic_check()).catch(() => undefined), [inTurn]);

  useEffect(
    () =>
      onEvent("mic.level", (payload) => {
        const level = Math.min(1, Math.max(0, Number((payload as { level?: unknown }).level) || 0));
        loudest.current = Math.max(loudest.current, level);
        if (level >= NOTHING) setNothing(false);
        if (level >= SPEECH) loudLooks.current += 1;
        if (loudLooks.current >= SPEECH_LOOKS) setHeard(true);
        setShown((before) => Math.max(level, before * 0.7)); // up at once, down gently
      }),
    [],
  );

  const pick = (name: string) => {
    loudLooks.current = 0;
    loudest.current = 0;
    setHeard(false);
    setNothing(false);
    setShown(0);
    setFailure(null);
    setChosen(name);
  };
  const forward = () => {
    // the rail's microphone, for the first recording too
    if (chosen !== null) void inTurn((api) => api.choose_mic(chosen)).catch(() => undefined);
    onDone();
  };
  const openSettings = () =>
    void getApi()
      .then((api) => api.open_mic_settings())
      .catch(() => undefined);

  const known = mics?.mics ?? [];
  const actions = (
    <>
      <GoButton label={strings.continueOn} onClick={forward} />
      <QuietButton label={strings.back} onClick={onBack} push />
    </>
  );
  return (
    <Frame title={strings.micTitle} actions={actions} firstRun onClose={noop} welcome={welcome}>
      <p className="mt-4 max-w-[36rem] text-ink/85">{strings.micLead}</p>
      <div className="mt-7">
        <label htmlFor={`${ids}-mic`} className="caps block text-[15px] leading-[18px] text-rule">
          {strings.microphone}
        </label>
        <div className="relative mt-3 max-w-[27.625rem]">
          <select
            id={`${ids}-mic`}
            value={chosen ?? ""}
            disabled={chosen === null}
            onChange={(event) => pick(event.target.value)}
            className="h-10 w-full appearance-none truncate rounded-[10px] bg-band pr-9 pl-3 text-ink disabled:text-muted"
          >
            <option value="">{strings.windowsDefault(mics?.default ?? "")}</option>
            {chosen && !known.includes(chosen) && <option value={chosen}>{strings.notConnected(chosen)}</option>}
            {known.map((mic) => (
              <option key={mic} value={mic}>
                {mic}
              </option>
            ))}
          </select>
          <ChevronIcon className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 text-muted" />
        </div>
      </div>
      <MicMeter level={failure ? 0 : shown} />
      <p role="status" className="mt-4 flex min-h-6 items-center gap-2">
        {failure ? null : heard ? (
          <>
            <CheckIcon className="draw-in text-rule" />
            <span className="font-semibold">{strings.micHeard}</span>
          </>
        ) : (
          <>
            <span aria-hidden="true" className="listening-dot" />
            <span className="caps text-[14px] leading-[18px] text-rule">{strings.listening}</span>
          </>
        )}
      </p>
      {(failure !== null || (nothing && !heard)) && (
        <div className="mt-4 max-w-[46rem]">
          <Banner
            message={failure ? strings.micCantOpen : strings.micQuiet}
            hint={failure ? strings.micCantOpenHint : strings.micQuietHint}
            action={{ label: strings.openMicSettings, onClick: openSettings }}
          />
        </div>
      )}
    </Frame>
  );
}

// The level as detents on a rule: the timed rule turned on its side, its squares filling from the
// left as the voice rises. Rule green, never red: nothing is being recorded.
function MicMeter({ level }: { level: number }) {
  const lit = Math.round(level * SQUARES);
  return (
    <div
      role="meter"
      aria-label={strings.micLevel}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(level * 100)}
      className="mic-meter mt-8"
    >
      {Array.from({ length: SQUARES }, (_, index) => (
        <span key={index} data-lit={index < lit || undefined} />
      ))}
    </div>
  );
}
