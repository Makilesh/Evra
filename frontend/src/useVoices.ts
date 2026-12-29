// The app's voices, for Settings: their download, the choices, and hearing one. Python sends the
// whole state as `voice.state`. The hook lives as long as the page: leaving it stops the sample.
import { type RefObject, useCallback, useEffect, useRef, useState } from "react";
import { getApi, onEvent, type EvraApi, type TalkStart, type VoiceFailed, type VoiceReply, type VoiceState } from "@/bridge";

/** Why a voice wasn't heard: nothing to play it on, a recording going on, or anything else. */
export type SoundProblem = "no_speaker" | "recording" | "error";

type Choices = Partial<Pick<VoiceState, "voice" | "starts_in">>;
type Queue = RefObject<Promise<unknown>>;

/** Calls made one after the other: Python runs each on a thread of its own, so two sent together
 *  could cross (a stop before its play, an older choice saved last). */
function inTurn(queue: Queue, call: (api: EvraApi) => Promise<VoiceReply>): Promise<VoiceReply> {
  const reply = queue.current
    .then(() => getApi())
    .then(call)
    .catch((): VoiceReply => ({ ok: false }));
  queue.current = reply;
  return reply;
}

export function useVoices() {
  const [state, setState] = useState<VoiceState | null>(null);
  /** What was just chosen, shown over the state until Python has answered. */
  const [chosen, setChosen] = useState<Choices>({});
  const [notSaved, setNotSaved] = useState(false);
  const [problem, setProblem] = useState<SoundProblem | null>(null);
  const open = useRef(false);
  /** States given so far: an answer to `voice_state` that comes after a newer one is dropped. */
  const given = useRef(0);
  const presses = useRef(0);
  const choices = useRef(0);
  const sounds: Queue = useRef(Promise.resolve());
  const saves: Queue = useRef(Promise.resolve());

  const read = useCallback(() => {
    const before = given.current;
    getApi()
      .then((api) => api.voice_state())
      .then((answer) => {
        if (answer && open.current && given.current === before) setState(answer);
      })
      .catch(() => {
        // the next voice.state says it all
      });
  }, []);

  /** The page is left: a voice pressed here goes quiet, whatever its play is up to. */
  const hush = useCallback(() => {
    if (presses.current > 0) void inTurn(sounds, (api) => api.stop_voice());
  }, []);

  useEffect(() => {
    open.current = true;
    const offs = [
      onEvent("voice.state", (payload) => {
        given.current++;
        setState(payload as VoiceState);
      }),
      // It comes after the state that ends the sample, and names no voice: what plays is only
      // ever the state's.
      onEvent("voice.failed", (payload) => setProblem((payload as VoiceFailed).reason)),
    ];
    read();
    return () => {
      open.current = false;
      offs.forEach((off) => off());
      hush();
    };
  }, [read, hush]);

  const play = useCallback(async (id: string) => {
    const press = ++presses.current;
    setProblem(null);
    const reply = await inTurn(sounds, async (api) => (open.current ? api.play_voice(id) : { ok: true }));
    if (reply.reason === "not_ready" && open.current) return read(); // the voices are gone: the row offers them
    if (reply.ok || reply.reason === "closing" || !open.current || press !== presses.current) return;
    setProblem(reply.reason === "recording" ? "recording" : "error");
  }, [read]);

  const stop = useCallback(() => void inTurn(sounds, (api) => api.stop_voice()), []);

  const choose = useCallback(async (choice: Choices, save: (api: EvraApi) => Promise<VoiceReply>) => {
    const nth = ++choices.current;
    setChosen((now) => ({ ...now, ...choice }));
    const reply = await inTurn(saves, save);
    if (!open.current) return;
    // not saved, it still applies until the app closes; refused for another reason, it doesn't
    const unsaved = reply.reason === "not_saved";
    setNotSaved(unsaved);
    if (reply.ok || unsaved) setState((now) => now && { ...now, ...choice });
    if (nth === choices.current) setChosen({});
  }, []);

  const chooseVoice = useCallback((id: string) => void choose({ voice: id }, (api) => api.set_voice(id)), [choose]);
  const chooseStart = useCallback(
    (where: TalkStart) => void choose({ starts_in: where }, (api) => api.set_talk_starts_in(where)),
    [choose],
  );

  /** Start or stop the download; refused, what is shown was out of date. */
  const ask = useCallback(
    async (call: (api: EvraApi) => Promise<VoiceReply>) => {
      let ok = false;
      try {
        ok = (await call(await getApi())).ok;
      } catch {
        // read again below
      }
      if (!ok) read();
    },
    [read],
  );
  const download = useCallback(() => void ask((api) => api.download_voices()), [ask]);
  const stopDownload = useCallback(() => void ask((api) => api.stop_voice_download()), [ask]);

  return {
    /** Null until Python has answered, and when it has no voices. */
    state: state && { ...state, ...chosen },
    /** The last choice couldn't be written to disk. */
    notSaved,
    /** Why the last voice pressed wasn't heard; it stays until the next press. */
    problem,
    play,
    stop,
    chooseVoice,
    chooseStart,
    download,
    stopDownload,
  };
}

export type Voices = ReturnType<typeof useVoices>;
