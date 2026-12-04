import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "@/App";
import { emit, setApiForTests, type EvraApi, type SetupCheck, type SetupRun, type SetupStep } from "@/bridge";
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
  it("looks at the PC, then suggests a setup with what it downloads and where it runs", async () => {
    firstRun();
    expect(await screen.findByRole("heading", { level: 1, name: "Set up Evra" })).toBeInTheDocument();
    expect(await screen.findByText("NVIDIA GeForce RTX 4070 (12 GB) · 32 GB memory · 120 GB free")).toBeInTheDocument();
    const best = screen.getByRole("radio", { name: /^Best/ });
    expect(best).toBeChecked();
    expect(best.closest("label")).toHaveTextContent("Suggested");
    expect(best.closest("label")).toHaveTextContent("The larger model, with the most reliable answers about your meetings. On the graphics card, a note in a minute or two.");
    expect(best.closest("label")).toHaveTextContent("gemma4:12b · Downloads 9.9 GB");
    expect(screen.getByText("Evra installs its own copy of the Ollama AI engine (554 MB), used only by Evra.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Set up Best" })).toBeEnabled();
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
          ? { ...option, runs_on: null }
          : option.id === "light"
            ? { ...option, fits_disk: false }
            : option,
      ),
    };
    firstRun({ check_setup: vi.fn(async () => ({ ok: true as const, ...check })) });
    const best = await screen.findByRole("radio", { name: /^Best/ });
    expect(best).toBeDisabled();
    expect(best.closest("label")).toHaveTextContent("Needs more graphics memory than this PC has.");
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
    for (const name of ["Speech models", "AI engine", "Note model", "Search model", "Check it works"]) {
      expect(screen.getByText(name)).toBeInTheDocument();
    }
    act(() => emit("setup.progress", { step: "model:gemma4:12b", done: 1_000_000_000, total: 8_022_000_000 }));
    const bar = screen.getByRole("progressbar", { name: "Note model" });
    expect(bar).toHaveAttribute("aria-valuenow", "12");
    now.mockReturnValue(1_002_000); // two seconds later, 200 MB more: 100 MB a second
    act(() => emit("setup.progress", { step: "model:gemma4:12b", done: 1_200_000_000, total: 8_022_000_000 }));
    expect(screen.getByText("1.2 GB of 8.0 GB · 100 MB/s")).toBeInTheDocument();
    // all downloads: 0.74 + 0.554 + 1.2 of 9.955 GB, 7.46 GB to go at 100 MB a second
    expect(screen.getByText("2.5 GB of 10.0 GB · about 1 min left")).toBeInTheDocument();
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

  it("ends with where notes run, and offers a lighter setup when notes were slow", async () => {
    const api = firstRun();
    await userEvent.click(await screen.findByRole("button", { name: "Set up Best" }));
    const notes = { ok: true, place: "partial" as const, gpu_share: 0.8, load_s: 9, answer_s: 3, tokens_per_s: 6 };
    act(() => emit("setup.state", run({ state: "done", result: { speech: true, search: true, notes, lighter: "light" } })));
    expect(screen.getByRole("heading", { level: 1, name: "Evra is ready" })).toBeInTheDocument();
    expect(screen.getByText("Notes run partly on the graphics card, so each takes a little longer.")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Light would write notes faster on this PC.");
    await userEvent.click(screen.getByRole("button", { name: "Switch to Light" }));
    expect(api.start_setup).toHaveBeenLastCalledWith("light");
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
