import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "@/App";
import {
  emit,
  setApiForTests,
  type CheckSetupReply,
  type EvraApi,
  type SetupCheck,
  type SetupRun,
  type SetupStep,
} from "@/bridge";
import { SetupView } from "@/components/SetupView";
import { noteFailureText, setEngineKind } from "@/strings";
import { SETTINGS, SETUP_CHECK, makeFakeApi } from "@/test/fakeApi";
import { useSetup } from "@/useSetup";

afterEach(() => {
  setApiForTests(null);
  setEngineKind("external");
  vi.restoreAllMocks();
});

const NOT_SET_UP = { done: false, profile: "", run: null, check: null };

function Harness({ firstRun = true }: { firstRun?: boolean }) {
  const setup = useSetup();
  if (!setup.state.loaded) return null;
  return <SetupView setup={setup} firstRun={firstRun} onClose={() => undefined} onFinished={() => undefined} />;
}

function firstRun(overrides: Partial<EvraApi> = {}) {
  const api = makeFakeApi({ setup_state: vi.fn(async () => NOT_SET_UP), ...overrides });
  setApiForTests(api);
  render(<Harness />);
  return api;
}

function step(fields: Partial<SetupStep> & Pick<SetupStep, "id" | "kind">): SetupStep {
  return { model: "", state: "waiting", done: 0, total: 0, stage: "", ...fields };
}

const STEPS: SetupStep[] = [
  step({ id: "speech", kind: "speech", state: "done", done: 740_000_000, total: 740_000_000 }),
  step({ id: "engine", kind: "engine", state: "done", done: 554_000_000, total: 554_000_000 }),
  step({ id: "model:gemma4:12b", kind: "note_model", model: "gemma4:12b", state: "active", total: 8_022_000_000 }),
  step({ id: "model:qwen3-embedding:0.6b", kind: "embedding_model", model: "qwen3-embedding:0.6b", total: 639_000_000 }),
  step({ id: "check", kind: "check" }),
];

function run(fields: Partial<SetupRun> = {}): SetupRun {
  return { state: "running", profile: "best", steps: STEPS, failure: null, result: {}, ...fields };
}

describe("choosing a setup", () => {
  it("looks at the PC, then suggests a setup measured against it, with what it downloads", async () => {
    firstRun();
    expect(await screen.findByRole("heading", { level: 1, name: "Set up Evra" })).toBeInTheDocument();
    // the card's size stays on its line (no-break spaces, which the matcher reads as spaces)
    for (const fact of ["NVIDIA GeForce RTX 4070 · 12 GB", "32 GB memory", "120 GB free on disk"]) {
      expect(await screen.findByText(fact)).toBeInTheDocument();
    }
    const best = screen.getByRole("radio", { name: "Best" });
    expect(best).toBeChecked();
    expect(best).toHaveAccessibleDescription(/^Suggested for this PC/);
    expect(best).toHaveAccessibleDescription(/The larger model, with the most reliable answers about your meetings\./);
    // its fit: 11 of the card's 12 GB, how quick a note is there, and what it downloads
    expect(best).toHaveAccessibleDescription(/11 of 12 GB/);
    expect(best).toHaveAccessibleDescription(/A note in a minute or two\./);
    expect(best).toHaveAccessibleDescription(/gemma4:12b · Downloads 9\.9 GB/);
    expect(screen.getByRole("radio", { name: "Light" })).toHaveAccessibleDescription(/5\.5 of 12 GB/);
    expect(screen.getByText("Evra installs its own copy of the Ollama AI engine (554 MB), used only by Evra.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Set up Best" })).toBeEnabled();
  });

  it("measures a setup against the PC's memory when it runs on the processor", async () => {
    const check: SetupCheck = {
      ...SETUP_CHECK,
      pc: { ...SETUP_CHECK.pc, gpu: "", gpu_vendor: "", gpu_mb: 0 },
      recommended: "light",
      options: SETUP_CHECK.options.map((option) =>
        option.id === "best" ? { ...option, runs_on: null } : option.id === "light" ? { ...option, runs_on: "cpu" as const } : option,
      ),
    };
    firstRun({ check_setup: vi.fn(async () => ({ ok: true as const, ...check })) });
    expect(await screen.findByText("No graphics card for AI")).toBeInTheDocument();
    const light = screen.getByRole("radio", { name: "Light" });
    expect(light).toBeChecked();
    expect(light).toHaveAccessibleDescription(/Memory\s*14 of 32 GB/);
    expect(light).toHaveAccessibleDescription(/On the processor, a long call's note can take 15 minutes or more\./);
    const best = screen.getByRole("radio", { name: "Best" });
    expect(best).toBeDisabled();
    expect(best).toHaveAccessibleDescription(/Needs 11 GB\s*This PC has no graphics card for AI\./);
  });

  it("downloads nothing until the owner chooses a setup and presses the button", async () => {
    const api = firstRun();
    await userEvent.click(await screen.findByRole("radio", { name: /Light/ }));
    expect(api.start_setup).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Set up Light" }));
    expect(api.start_setup).toHaveBeenCalledWith("light");
  });

  it("can't choose a setup this PC can't run, or one the disk has no room for", async () => {
    const check: SetupCheck = {
      ...SETUP_CHECK,
      recommended: "transcripts",
      options: SETUP_CHECK.options.map((option) =>
        option.id === "best"
          ? { ...option, runs_on: null, need_gpu_mb: 16_000 }
          : option.id === "light"
            ? { ...option, fits_disk: false }
            : option,
      ),
    };
    firstRun({ check_setup: vi.fn(async () => ({ ok: true as const, ...check })) });
    const best = await screen.findByRole("radio", { name: /^Best/ });
    expect(best).toBeDisabled();
    // what it needs, then what this PC has
    expect(best).toHaveAccessibleDescription(/Needs 16 GB\s*This PC has 12 GB\./);
    const light = screen.getByRole("radio", { name: /Light/ });
    expect(light).toBeDisabled();
    expect(light.closest("label")).toHaveTextContent("Needs 8.3 GB free on the disk.");
    expect(screen.getByRole("radio", { name: /Transcripts only/ })).toBeChecked();
  });

  it("uses the Ollama already on this PC when it is new enough", async () => {
    const check: SetupCheck = {
      ...SETUP_CHECK,
      engine: { kind: "external", available: true, found: "0.34.6", usable: true, installed: true, download_mb: 0 },
    };
    firstRun({ check_setup: vi.fn(async () => ({ ok: true as const, ...check })) });
    expect(await screen.findByText("Evra uses the Ollama already on this PC (version 0.34.6).")).toBeInTheDocument();
  });

  it("says an installed Ollama isn't running, and looks again once it is started", async () => {
    const check: SetupCheck = {
      ...SETUP_CHECK,
      engine: { ...SETUP_CHECK.engine, installed: true, found: "" },
    };
    const api = firstRun({ check_setup: vi.fn(async () => ({ ok: true as const, ...check })) });
    expect(await screen.findByText(/Ollama is installed here but isn't running/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Check again" }));
    expect(api.check_setup).toHaveBeenCalledTimes(2);
  });

  it("says when the PC couldn't be looked at, and looks again", async () => {
    const check_setup = vi
      .fn<EvraApi["check_setup"]>()
      .mockRejectedValueOnce(new Error("no"))
      .mockResolvedValue({ ok: true as const, ...SETUP_CHECK });
    firstRun({ check_setup });
    expect(await screen.findByRole("alert")).toHaveTextContent("Evra couldn't look at this PC.");
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("radio", { name: /^Best/ })).toBeChecked();
  });

  it("says why a setup didn't start", async () => {
    firstRun({ start_setup: vi.fn(async () => ({ ok: false, reason: "busy" as const })) });
    await userEvent.click(await screen.findByRole("button", { name: "Set up Best" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Evra is recording or writing a note. Set up once it's finished.");
  });

  it("can be put off", async () => {
    const api = firstRun();
    await userEvent.click(await screen.findByRole("button", { name: "Set up later" }));
    expect(api.skip_setup).toHaveBeenCalled();
  });
});

describe("a setup run", () => {
  it("shows each download on the rule, with its bytes, speed and time left, and stops on request", async () => {
    const now = vi.spyOn(Date, "now").mockReturnValue(1_000_000);
    const api = firstRun();
    await userEvent.click(await screen.findByRole("button", { name: "Set up Best" }));
    act(() => emit("setup.state", run()));
    expect(screen.getByRole("heading", { level: 1, name: "Setting up Best" })).toBeInTheDocument();
    const parts = screen.getByRole("list", { name: "What setup downloads and checks" });
    for (const name of ["Speech models", "AI engine", "Note model", "Search model", "Check it works"]) {
      expect(within(parts).getByText(name)).toBeInTheDocument();
    }
    // each step's state is read out, and the one coming in is the current step
    expect(within(parts).getByText("Speech models")).toHaveTextContent("Speech models, done");
    expect(within(parts).getByText("Note model").closest("li")).toHaveAttribute("aria-current", "step");
    act(() => emit("setup.progress", { step: "model:gemma4:12b", done: 1_000_000_000, total: 8_022_000_000 }));
    const bar = screen.getByRole("progressbar", { name: "Note model" });
    expect(bar).toHaveAttribute("aria-valuenow", "12");
    now.mockReturnValue(1_002_000); // two seconds later, 200 MB more: 100 MB a second
    act(() => emit("setup.progress", { step: "model:gemma4:12b", done: 1_200_000_000, total: 8_022_000_000 }));
    expect(screen.getByText("1.2 GB of 8.0 GB · 100 MB/s")).toBeInTheDocument();
    // all downloads: 0.74 + 0.554 + 1.2 of 9.955 GB, 7.46 GB to go at 100 MB a second
    expect(screen.getByText("2.5 GB of 10.0 GB · about 1 min left")).toBeInTheDocument();
    expect(screen.getByText("25%")).toBeInTheDocument();
    expect(screen.getByRole("progressbar", { name: "All downloads" })).toHaveAttribute("aria-valuenow", "25");
    await userEvent.click(screen.getByRole("button", { name: "Stop" }));
    expect(api.stop_setup).toHaveBeenCalled();
  });

  it("says why a run failed, and tries the same setup again", async () => {
    const api = firstRun();
    await userEvent.click(await screen.findByRole("button", { name: "Set up Best" }));
    act(() => emit("setup.state", run({ state: "failed", failure: "network" })));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "The download stopped because the connection dropped. Check the internet connection and try again; finished parts are kept.",
    );
    await userEvent.click(within(screen.getByRole("alert")).getByRole("button", { name: "Try again" }));
    expect(api.start_setup).toHaveBeenLastCalledWith("best");
  });

  it("resumes a stopped run, or goes back to the choices", async () => {
    const api = firstRun();
    await userEvent.click(await screen.findByRole("button", { name: "Set up Best" }));
    act(() => emit("setup.state", run({ state: "stopped" })));
    expect(screen.getByRole("alert")).toHaveTextContent("Setup paused.");
    await userEvent.click(screen.getByRole("button", { name: "Resume" }));
    expect(api.start_setup).toHaveBeenCalledTimes(2);
    act(() => emit("setup.state", run({ state: "stopped" })));
    await userEvent.click(screen.getByRole("button", { name: "Choose another setup" }));
    expect(await screen.findByRole("radio", { name: /^Best/ })).toBeInTheDocument();
  });

  it("ends stamped with the model and where it runs, and offers a lighter setup when notes were slow", async () => {
    const api = firstRun();
    await userEvent.click(await screen.findByRole("button", { name: "Set up Best" }));
    const notes = { ok: true, place: "partial" as const, gpu_share: 0.8, load_s: 9, answer_s: 3, tokens_per_s: 6 };
    act(() => emit("setup.state", run({ state: "done", result: { speech: true, search: true, notes, lighter: "light" } })));
    expect(screen.getByRole("heading", { level: 1, name: "Evra is ready" })).toBeInTheDocument();
    for (const line of ["Set up on this PC", "gemma4:12b", "Partly on the graphics card"]) {
      expect(screen.getByText(line)).toBeInTheDocument();
    }
    expect(screen.getByText("Part of the model runs on the processor, so each note takes a little longer.")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Light would write notes faster on this PC.");
    await userEvent.click(screen.getByRole("button", { name: "Switch to Light" }));
    expect(api.start_setup).toHaveBeenLastCalledWith("light");
  });
});

describe("the rail on first run", () => {
  const current = () =>
    within(screen.getByRole("list", { name: "Setup" }))
      .getAllByRole("listitem")
      .find((item) => item.getAttribute("aria-current") === "step")?.textContent;

  it("follows setup from looking at the PC to ready to record", async () => {
    let answer: (reply: CheckSetupReply) => void = () => undefined;
    firstRun({ check_setup: vi.fn(() => new Promise<CheckSetupReply>((resolve) => (answer = resolve))) });
    await screen.findByRole("list", { name: "Setup" });
    expect(current()).toBe("Look at this PC");
    await act(async () => answer({ ok: true, ...SETUP_CHECK }));
    await screen.findByRole("radio", { name: "Best" });
    expect(current()).toBe("Choose a setup");
    await userEvent.click(screen.getByRole("button", { name: "Set up Best" }));
    act(() => emit("setup.state", run()));
    expect(current()).toBe("Download");
    const checking = STEPS.map((one) => ({ ...one, state: one.kind === "check" ? ("active" as const) : ("done" as const) }));
    act(() => emit("setup.state", run({ steps: checking })));
    expect(current()).toBe("Check it works");
    act(() => emit("setup.state", run({ state: "done", result: { speech: true, search: true } })));
    expect(current()).toBe("Ready to record");
  });

  it("is only on first run: from Settings the page closes instead", async () => {
    setApiForTests(makeFakeApi({ setup_state: vi.fn(async () => NOT_SET_UP) }));
    render(<Harness firstRun={false} />);
    expect(await screen.findByRole("button", { name: "Close setup" })).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Setup" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Set up later" })).toBeNull();
  });
});

describe("in the window", () => {
  it("has the window on first run, then opens the meetings once a setup is done", async () => {
    let done = false;
    setApiForTests(makeFakeApi({ setup_state: vi.fn(async () => ({ ...NOT_SET_UP, done })) }));
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Set up Best" }));
    expect(screen.queryByText("Launch moves to October 14.")).toBeNull();
    done = true; // Python saved the setup once its check passed
    act(() => emit("setup.state", run({ state: "done", result: { speech: true, search: true } })));
    await userEvent.click(screen.getByRole("button", { name: "Open Evra" }));
    expect(await screen.findByText("Launch moves to October 14.")).toBeInTheDocument();
  });

  it("opens the meetings when setup is put off", async () => {
    setApiForTests(makeFakeApi({ setup_state: vi.fn(async () => NOT_SET_UP) }));
    render(<App />);
    await userEvent.click(await screen.findByRole("button", { name: "Set up later" }));
    expect(await screen.findByText("Launch moves to October 14.")).toBeInTheDocument();
  });

  it("opens from Settings, and closes back to Settings while a run goes on", async () => {
    setApiForTests(makeFakeApi());
    render(<App />);
    await screen.findByText("Launch moves to October 14.");
    await userEvent.keyboard("{Control>},{/Control}");
    await userEvent.click(await screen.findByRole("button", { name: "Change setup" }));
    expect(screen.getByRole("heading", { level: 1, name: "Set up Evra" })).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Set up Best" }));
    act(() => emit("setup.state", run()));
    await userEvent.click(screen.getByRole("button", { name: "Close setup" }));
    expect(screen.getByRole("heading", { level: 1, name: "Settings" })).toBeInTheDocument();
    expect(screen.getByText(/^Setting up Best…/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show setup" }));
    expect(screen.getByRole("heading", { level: 1, name: "Setting up Best" })).toBeInTheDocument();
  });

  it("speaks of Evra's own engine in a note's failure once setup installed it", async () => {
    setApiForTests(makeFakeApi({ get_settings: vi.fn(async () => ({ ...SETTINGS, engine: "managed" as const })) }));
    render(<App />);
    await screen.findByText("Launch moves to October 14.");
    await waitFor(() => expect(noteFailureText("ollama_down")).toBe("Evra's AI engine stopped. Try again to start it."));
  });
});
