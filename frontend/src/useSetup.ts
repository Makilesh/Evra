// First-run setup's state in the window: whether setup is behind the owner, the last look at
// the PC, and the run of downloads this window started or found running (evra.setup.service).
import { useCallback, useEffect, useRef, useState } from "react";
import {
  getApi,
  onEvent,
  type SetupCheck,
  type SetupProgress,
  type SetupRefusal,
  type SetupRun,
  type SetupState,
} from "@/bridge";

/** How far back the download speed looks: long enough to be steady, short enough to follow. */
const SPEED_WINDOW_MS = 6_000;
/** Less than this much to go on and the speed is not shown yet. */
const SPEED_MIN_SPAN_MS = 1_500;

export interface SetupInfo {
  /** setup_state answered; when it fails, the app counts as set up. */
  loaded: boolean;
  /** Setup is behind the owner: finished, put off, or an install from before it. */
  done: boolean;
  profile: string;
  check: SetupCheck | null;
  checking: boolean;
  checkFailed: boolean;
  /** The run this window started or found running; null before one and after `finish`. */
  run: SetupRun | null;
  /** Bytes a second of the download now running, once there is enough to tell. */
  speed: number | null;
  refusal: SetupRefusal | null;
}

const INITIAL: SetupInfo = {
  loaded: false,
  done: false,
  profile: "",
  check: null,
  checking: false,
  checkFailed: false,
  run: null,
  speed: null,
  refusal: null,
};

interface Sample {
  at: number;
  done: number;
}

const running = (run: SetupRun | null) => run !== null && (run.state === "running" || run.state === "stopping");

/** `onSettled` runs when setup changed the settings: a run finished, or setup was put off. */
export function useSetup(onSettled?: () => void) {
  const [state, setState] = useState<SetupInfo>(INITIAL);
  const samples = useRef(new Map<string, Sample[]>());
  const settled = useRef(onSettled);
  useEffect(() => {
    settled.current = onSettled;
  });

  useEffect(() => {
    let alive = true;
    const offs = [
      onEvent("setup.state", (payload) => {
        const run = payload as SetupRun;
        setState((s) => ({ ...s, run, speed: running(run) ? s.speed : null }));
        if (run.state === "done") settled.current?.();
      }),
      onEvent("setup.progress", (payload) => {
        const { step, done, total } = payload as SetupProgress;
        const now = Date.now();
        const kept = (samples.current.get(step) ?? []).filter((sample) => now - sample.at <= SPEED_WINDOW_MS);
        kept.push({ at: now, done });
        samples.current.set(step, kept);
        const first = kept[0];
        const span = now - first.at;
        const speed = span >= SPEED_MIN_SPAN_MS && done > first.done ? ((done - first.done) * 1000) / span : null;
        setState((s) =>
          s.run
            ? {
                ...s,
                speed,
                run: {
                  ...s.run,
                  steps: s.run.steps.map((one) => (one.id === step ? { ...one, done, total: total || one.total } : one)),
                },
              }
            : s,
        );
      }),
    ];
    getApi()
      .then((api) => api.setup_state())
      .then((setup: SetupState) => {
        if (!alive) return;
        // a run that ended before this window opened is not shown: the page starts at the choices
        const run = running(setup.run) ? setup.run : null;
        setState((s) => ({ ...s, loaded: true, done: setup.done, profile: setup.profile, check: setup.check, run }));
      })
      .catch(() => {
        if (alive) setState((s) => ({ ...s, loaded: true, done: true }));
      });
    return () => {
      alive = false;
      offs.forEach((off) => off());
    };
  }, []);

  /** Look at the PC again (downloads nothing). */
  const check = useCallback(async () => {
    setState((s) => ({ ...s, checking: true, checkFailed: false }));
    try {
      const reply = await (await getApi()).check_setup();
      if (!reply.ok) throw new Error("no setup service");
      const { ok: _ok, ...found } = reply;
      setState((s) => ({ ...s, checking: false, check: found }));
    } catch {
      setState((s) => ({ ...s, checking: false, checkFailed: true }));
    }
  }, []);

  const start = useCallback(async (profile: string) => {
    samples.current.clear();
    setState((s) => ({ ...s, refusal: null, speed: null }));
    let reason: SetupRefusal = "invalid";
    try {
      const reply = await (await getApi()).start_setup(profile);
      if (reply.ok) {
        // the run's first state may come after this reply: show it running meanwhile
        setState((s) =>
          running(s.run) ? s : { ...s, run: { state: "running", profile, steps: [], failure: null, result: {} } },
        );
        return true;
      }
      reason = reply.reason ?? "invalid";
    } catch {
      // refused below
    }
    setState((s) => ({ ...s, refusal: reason }));
    return false;
  }, []);

  const stop = useCallback(async () => {
    try {
      await (await getApi()).stop_setup();
    } catch {
      // the run goes on; its next state says so
    }
  }, []);

  /** Set up later: the app opens, notes wait until the owner sets them up in Settings. */
  const skip = useCallback(async () => {
    try {
      const reply = await (await getApi()).skip_setup();
      if (reply.ok) {
        setState((s) => ({ ...s, done: true, profile: "later" }));
        settled.current?.();
      }
      return reply.ok;
    } catch {
      return false;
    }
  }, []);

  /** After a run: read again whether setup is done (Python saved it), and leave the outcome. */
  const finish = useCallback(async () => {
    try {
      const setup = await (await getApi()).setup_state();
      setState((s) => ({ ...s, done: setup.done, profile: setup.profile, run: null }));
    } catch {
      setState((s) => ({ ...s, run: null }));
    }
  }, []);

  /** Back to the choices after a run that stopped or failed. */
  const choose = useCallback(() => setState((s) => ({ ...s, run: null, refusal: null })), []);

  return { state, check, start, stop, skip, finish, choose };
}

export type Setup = ReturnType<typeof useSetup>;
