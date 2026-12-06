// Where first-run setup has got, for the page that shows it and the rail that tracks it (the
// welcome card's, which runs two steps longer than setup: the name and the microphone first).
import type { SetupRun } from "@/bridge";

export type Phase = "choose" | "running" | "done" | "stopped" | "failed";

export function phaseOf(run: SetupRun | null): Phase {
  if (run === null || run.state === "idle") return "choose";
  if (run.state === "running" || run.state === "stopping") return "running";
  return run.state;
}

/** How far setup has got, for the rail: looking, choosing, downloading, checking, ready. */
export function reached(phase: Phase, run: SetupRun | null, looked: boolean): number {
  if (phase === "choose") return looked ? 1 : 0;
  if (phase === "done") return 4;
  const check = run?.steps.find((step) => step.kind === "check");
  return check && check.state !== "waiting" ? 3 : 2;
}
