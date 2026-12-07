import { useCallback, useEffect, useRef, useState } from "react";
import { getApi } from "@/bridge";

/** Where starting the owner's Ollama stands: "idle" (not tried, or nothing to start), "starting",
 *  "ready" (it answers), "failed" (it didn't start). */
export type OllamaStart = "idle" | "starting" | "ready" | "failed";

export interface OwnerOllama {
  state: OllamaStart;
  /** Start it, if it isn't running, and wait until it answers: true once it does. */
  start: () => Promise<boolean>;
}

/** The Ollama the owner installed, when Evra can start it (`enabled`): started once as the page
 *  opens, and again on request. Null when there is nothing Evra can start. */
export function useOwnerOllama(enabled: boolean): OwnerOllama | null {
  const [state, setState] = useState<OllamaStart>(enabled ? "starting" : "idle");
  const asked = useRef(false);

  const start = useCallback(() => {
    setState("starting");
    return getApi()
      .then((api) => api.start_ollama())
      .then((reply) => reply.ok)
      .catch(() => false)
      .then((ok) => {
        setState(ok ? "ready" : "failed");
        return ok;
      });
  }, []);

  useEffect(() => {
    if (!enabled || asked.current) return;
    asked.current = true; // once as the page opens: a running Ollama answers at once
    void start();
  }, [enabled, start]);

  return enabled ? { state, start } : null;
}
