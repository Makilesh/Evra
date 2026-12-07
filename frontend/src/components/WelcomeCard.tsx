import { type CSSProperties, useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { getApi, onEvent, type EvraApi, type MicCheckReply, type MicList, type Theme } from "@/bridge";
import { Banner } from "@/components/Banner";
import { CheckIcon, ChevronIcon } from "@/components/icons";
import { ThemePicker } from "@/components/SettingsView";
import { Frame, GoButton, JourneyRail, QuietButton, SetupPage, type WelcomeFrame } from "@/components/SetupView";
import { Wordmark } from "@/components/Wordmark";
import { OWNER_NAME_MAX, tidyName } from "@/ownerName";
import { phaseOf, reached } from "@/setupPhase";
import { strings } from "@/strings";
import type { Setup } from "@/useSetup";

type Stage = "name" | "mic" | "setup";
type Cover = "shown" | "lifting" | "gone";

/** The cover lifts over 720ms; past this it is taken away anyway, as if it had. */
const LIFT_MS = 900;
/** The card leaves over 260ms; past this it is closed anyway, as if it had. */
const LEAVE_MS = 400;
const noop = () => undefined;

/** Windows asks for less motion: the cover and the card go at once. */
const still = () =>
  typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

// The welcome card (DESIGN.md, Welcome card). On first run it sits over the app, which is dimmed
// and can't be used until it leaves, as other apps set up inside their own window. Its cover comes
// first; lifted, the sheets under it ask the owner's name and theme, check the microphone and set
// up the AI, with the rail tracking the way. Setup done or put off, it leaves for the app.
export function WelcomeCard({
  setup,
  name,
  theme,
  onTheme,
  onNamed,
  onClosed,
}: {
  setup: Setup;
  /** The name the app has saved ("" for none): the name sheet starts from it. */
  name: string;
  theme: Theme;
  onTheme: (theme: Theme) => void;
  /** A name was saved here: the app reads it again. */
  onNamed: (name: string) => void;
  /** The card has left: the app is the owner's. */
  onClosed: () => void;
}) {
  const [cover, setCover] = useState<Cover>("shown");
  const [stage, setStage] = useState<Stage>("name");
  const [named, setNamed] = useState<string | null>(null); // saved here; until then, the app's
  const [leaving, setLeaving] = useState(false);

  // Once, however it leaves: setup is read again for the app (a finished run is saved as done in
  // Python, a stopped one is left behind), and the app is the owner's.
  const { finish } = setup;
  const closed = useRef(false);
  const close = useCallback(() => {
    if (closed.current) return;
    closed.current = true;
    void finish();
    onClosed();
  }, [finish, onClosed]);
  const leave = useCallback(() => {
    if (still()) close();
    else setLeaving(true); // the scrim fades and the card rises, then it closes
  }, [close]);
  useEffect(() => {
    if (!leaving) return;
    const timer = window.setTimeout(close, LEAVE_MS);
    return () => window.clearTimeout(timer);
  }, [leaving, close]);

  const lifted = useCallback(() => setCover("gone"), []);
  const begin = () => {
    void setup.check(); // look at the PC while the owner names themselves: the choices are ready sooner
    setCover(still() ? "gone" : "lifting");
  };

  // Set up later leaves for the app at once: nothing is left for the card to do.
  const welcomeSetup: Setup = {
    ...setup,
    skip: async () => {
      const ok = await setup.skip();
      if (ok) leave();
      return ok;
    },
  };

  const phase = phaseOf(setup.state.run);
  const at =
    stage === "name" ? 0 : stage === "mic" ? 1 : 2 + reached(phase, setup.state.run, setup.state.check !== null);
  const shownName = named ?? name;
  const welcome: WelcomeFrame = { name: shownName, onBack: () => setStage("mic") };

  return (
    <div
      className="welcome-scrim"
      data-leaving={leaving || undefined}
      onAnimationEnd={(event) => {
        if (event.target === event.currentTarget && event.animationName === "welcome-leave") close();
      }}
    >
      <div role="dialog" aria-modal="true" aria-label={strings.welcomeLabel} inert={leaving} className="welcome-card enter">
        {cover !== "shown" && (
          <div className="grid h-full grid-cols-[var(--rail-w)_minmax(0,1fr)]">
            <JourneyRail
              steps={strings.welcomeJourney}
              at={at}
              live={stage === "setup" && phase === "running"}
              stalled={stage === "setup" && (phase === "stopped" || phase === "failed")}
              finePrint={stage === "setup" ? strings.setupFinePrint : ""}
            />
            <div className="relative min-h-0 min-w-0 bg-pad">
              {stage === "name" ? (
                <NameStage
                  saved={shownName}
                  answered={named !== null}
                  theme={theme}
                  onTheme={onTheme}
                  welcome={welcome}
                  onDone={(saved) => {
                    setNamed(saved);
                    onNamed(saved);
                    setStage("mic");
                  }}
                />
              ) : stage === "mic" ? (
                <MicStage welcome={welcome} onBack={() => setStage("name")} onDone={() => setStage("setup")} />
              ) : (
                <SetupPage setup={welcomeSetup} firstRun onClose={noop} onFinished={leave} welcome={welcome} />
              )}
            </div>
          </div>
        )}
        {cover !== "gone" && <WelcomeCover lifting={cover === "lifting"} onBegin={begin} onLifted={lifted} />}
      </div>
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
  // In the commit that shows the card: no frame shows the dialog without the focus in it.
  useLayoutEffect(() => go.current?.focus(), []);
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
      className="welcome-cover"
    >
      <span className="cover-rule" aria-hidden="true" />
      <div className="cover-name">
        {/* the app icon's brush lettering, as the rail draws it, at the cover's size */}
        <h1 id={`${ids}-name`}>
          <Wordmark label={strings.appName} className="h-[clamp(4.5rem,9vw,6.25rem)] w-auto" />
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
        <div className="welcome-step mt-5" style={{ "--i": strings.coverSteps.length + 1 } as CSSProperties}>
          <GoButton ref={go} label={strings.getStarted} onClick={onBegin} />
        </div>
      </div>
    </section>
  );
}

// --- your name --------------------------------------------------------------------------------

function NameStage({
  saved,
  answered,
  theme,
  onTheme,
  welcome,
  onDone,
}: {
  saved: string;
  answered: boolean; // a name was saved on this card already, even an empty one
  theme: Theme;
  onTheme: (theme: Theme) => void;
  welcome: WelcomeFrame;
  onDone: (name: string) => void;
}) {
  const ids = useId();
  const field = useRef<HTMLInputElement>(null);
  const [draft, setDraft] = useState(saved);
  const [shown, setShown] = useState(saved);
  const [guess, setGuess] = useState(""); // the name Windows has, once it has filled the field
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  if (saved !== shown) {
    // the saved name came in after the page opened: it fills the field unless something was typed
    // (Windows' name, still as it came, was not typed)
    setShown(saved);
    if (draft === shown || (guess !== "" && draft === guess)) setDraft(saved);
  }
  useEffect(() => field.current?.focus(), []); // after the frame's heading: typing goes to the name

  // No name saved: the field starts from the one Windows has, if it is still empty when that
  // comes. A saved name is the owner's own, so Windows isn't asked; nor is it once a name was
  // answered here, even an empty one: Windows' name, cleared, stays cleared.
  useEffect(() => {
    if (saved || answered) return;
    let live = true;
    getApi()
      .then((api) => api.guess_owner_name())
      .then(({ name }) => {
        if (!live || !name || field.current?.value !== "") return; // something was typed: it stays
        setDraft(name);
        setGuess(name);
      })
      .catch(() => undefined); // no name from Windows: the field starts empty
    return () => {
      live = false;
    };
  }, [saved, answered]);
  // All of it selected, once, so typing another name replaces it. Not select(): in WebView2 that
  // also takes the focus, which may have moved on to the theme by now.
  useLayoutEffect(() => {
    if (guess) field.current?.setSelectionRange(0, field.current.value.length);
  }, [guess]);
  const fromWindows = guess !== "" && draft === guess;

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
        {failed ? strings.ownNameNotSaved : fromWindows ? strings.nameFromWindows : strings.nameHelp}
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
