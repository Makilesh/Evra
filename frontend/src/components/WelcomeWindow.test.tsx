import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { emit, setApiForTests, type EvraApi, type SetupRun, type SetupStep } from "@/bridge";
import { WelcomeWindow } from "@/components/WelcomeWindow";
import { SETTINGS, makeFakeApi } from "@/test/fakeApi";

const NOT_SET_UP = { done: false, profile: "", run: null, check: null };

// Windows asks for less motion unless a test says otherwise: Get started then takes the cover away
// at once (jsdom runs no animations to wait for).
function motion(reduced: boolean) {
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => ({
      matches: reduced && query.includes("reduce"),
      media: query,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    })),
  );
}

beforeEach(() => motion(true));

afterEach(() => {
  setApiForTests(null);
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  document.documentElement.classList.remove("dark");
});

function open(overrides: Partial<EvraApi> = {}) {
  const api = makeFakeApi({ setup_state: vi.fn(async () => NOT_SET_UP), ...overrides });
  setApiForTests(api);
  render(<WelcomeWindow />);
  return api;
}

async function begin(overrides: Partial<EvraApi> = {}) {
  const api = open(overrides);
  await userEvent.click(await screen.findByRole("button", { name: "Get started" }));
  return api;
}

const nameField = () => screen.getByRole("textbox", { name: "What should Evra call you?" });

async function atMic(overrides: Partial<EvraApi> = {}) {
  const api = await begin(overrides);
  await userEvent.click(screen.getByRole("button", { name: "Continue" }));
  await screen.findByRole("heading", { level: 1, name: "Can Evra hear you?" });
  return api;
}

async function atSetup(overrides: Partial<EvraApi> = {}) {
  const api = await begin(overrides);
  await userEvent.type(nameField(), "Sam{Enter}");
  await screen.findByRole("heading", { level: 1, name: "Can Evra hear you?" });
  await userEvent.click(screen.getByRole("button", { name: "Continue" }));
  await screen.findByRole("heading", { level: 1, name: "Set up Evra" });
  return api;
}

const current = () =>
  within(screen.getByRole("list", { name: "Setup" }))
    .getAllByRole("listitem")
    .find((item) => item.getAttribute("aria-current") === "step")?.textContent;

function step(fields: Partial<SetupStep> & Pick<SetupStep, "id" | "kind">): SetupStep {
  return { model: "", state: "waiting", done: 0, total: 0, stage: "", ...fields };
}

function run(fields: Partial<SetupRun> = {}): SetupRun {
  const steps = [step({ id: "speech", kind: "speech", state: "active", total: 740_000_000 }), step({ id: "check", kind: "check" })];
  return { state: "running", profile: "best", steps, failure: null, result: {}, ...fields };
}

describe("the cover", () => {
  it("opens on the app's name and the way in, with Get started focused", async () => {
    open();
    expect(await screen.findByRole("heading", { level: 1, name: "Evra" })).toBeInTheDocument();
    for (const way of ["Tell Evra your name", "Check your microphone", "Set up the AI that writes your notes"]) {
      expect(screen.getByText(way)).toBeInTheDocument();
    }
    expect(screen.getByRole("button", { name: "Get started" })).toHaveFocus();
    expect(screen.queryByRole("list", { name: "Setup" })).toBeNull();
  });

  it("has the window's own buttons, as it has no frame of Windows'", async () => {
    const api = open();
    await userEvent.click(await screen.findByRole("button", { name: "Minimize" }));
    expect(api.minimize_window).toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Close Evra" }));
    expect(api.close_window).toHaveBeenCalled();
  });

  it("lifts on Get started, and Evra looks at the PC while the owner answers", async () => {
    const api = await begin();
    expect(screen.queryByRole("button", { name: "Get started" })).toBeNull();
    expect(screen.getByRole("heading", { level: 1, name: "What should Evra call you?" })).toBeInTheDocument();
    expect(api.check_setup).toHaveBeenCalled();
    expect(current()).toBe("Your name");
  });

  it("lifts over the top when motion is allowed, with the first sheet already under it", async () => {
    motion(false);
    open();
    await userEvent.click(await screen.findByRole("button", { name: "Get started" }));
    const cover = screen.getByRole("heading", { level: 1, name: "Evra" }).closest("section");
    expect(cover).toHaveAttribute("data-lifting");
    expect(cover).toHaveAttribute("inert");
    expect(screen.getByRole("heading", { level: 1, name: "What should Evra call you?" })).toBeInTheDocument();
    await waitFor(() => expect(cover).not.toBeInTheDocument(), { timeout: 2_000 });
  });

  it("says so when it can't reach Python, and how to close it", async () => {
    open({
      get_settings: vi.fn(async () => {
        throw new Error("down");
      }),
    });
    expect(await screen.findByText(/couldn't reach its Python side/)).toBeInTheDocument();
    expect(screen.getByText("Press Alt+F4 to close this window.")).toBeInTheDocument();
  });
});

describe("your name", () => {
  it("is asked first, saved tidied, and the microphone comes next", async () => {
    const api = await begin();
    expect(nameField()).toHaveFocus();
    await userEvent.type(nameField(), "  Sam   Rivera ");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(api.set_owner_name).toHaveBeenCalledWith("Sam Rivera");
    expect(await screen.findByRole("heading", { level: 1, name: "Can Evra hear you?" })).toBeInTheDocument();
    expect(current()).toBe("Your microphone");
  });

  it("can be left empty: Evra then calls no one by name", async () => {
    const api = await begin();
    await userEvent.keyboard("{Enter}");
    expect(api.set_owner_name).toHaveBeenCalledWith("");
    expect(await screen.findByRole("heading", { level: 1, name: "Can Evra hear you?" })).toBeInTheDocument();
  });

  it("starts from the name saved before, and stays when the name can't be saved", async () => {
    await begin({
      get_settings: vi.fn(async () => ({ ...SETTINGS, owner_name: "Priya" })),
      set_owner_name: vi.fn(async () => ({ ok: false })),
    });
    await waitFor(() => expect(nameField()).toHaveValue("Priya"));
    await userEvent.type(nameField(), "{Enter}");
    expect(await screen.findByText("Evra couldn't save your name. Try again.")).toBeInTheDocument();
    expect(nameField()).toHaveAttribute("aria-invalid", "true");
  });

  it("offers the theme beside it, applied at once", async () => {
    const api = await begin();
    await userEvent.click(screen.getByRole("radio", { name: "Dark" }));
    expect(api.set_theme).toHaveBeenCalledWith("dark");
    expect(document.documentElement).toHaveClass("dark");
  });
});

describe("your microphone", () => {
  it("measures the chosen microphone and says when it hears a voice", async () => {
    const api = await atMic();
    await waitFor(() => expect(api.check_mic).toHaveBeenCalledWith(""));
    expect(screen.getByText("Listening…")).toBeInTheDocument();
    const meter = screen.getByRole("meter", { name: "Microphone level" });
    act(() => emit("mic.level", { level: 0.1 })); // the room
    expect(meter).toHaveAttribute("aria-valuenow", "10");
    expect(screen.queryByText("Evra hears you.")).toBeNull();
    for (let look = 0; look < 4; look += 1) act(() => emit("mic.level", { level: 0.6 }));
    expect(meter).toHaveAttribute("aria-valuenow", "60");
    expect(screen.getByText("Evra hears you.")).toBeInTheDocument();
  });

  it("measures another microphone once chosen, keeps it for recording, and lets it go", async () => {
    const api = await atMic();
    const select = screen.getByRole("combobox", { name: "Microphone" });
    await waitFor(() => expect(select).toBeEnabled());
    expect(select).toHaveDisplayValue("Windows default (Headset (realme Buds Air7))");
    await userEvent.selectOptions(select, "Microphone Array (Realtek(R) Audio)");
    await waitFor(() => expect(api.check_mic).toHaveBeenLastCalledWith("Microphone Array (Realtek(R) Audio)"));
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Set up Evra" })).toBeInTheDocument();
    await waitFor(() => expect(api.stop_mic_check).toHaveBeenCalled());
    expect(api.choose_mic).toHaveBeenCalledWith("Microphone Array (Realtek(R) Audio)");
  });

  it("lets the microphone go only after the check it ends has started", async () => {
    const said: string[] = [];
    let opened: () => void = () => undefined;
    await atMic({
      check_mic: vi.fn(async () => {
        await new Promise<void>((resolve) => (opened = resolve)); // the stream takes a while to open
        said.push("check");
        return { ok: true };
      }),
      stop_mic_check: vi.fn(async () => {
        said.push("stop");
        return { ok: true };
      }),
    });
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    await screen.findByRole("heading", { level: 1, name: "Set up Evra" });
    expect(said).toEqual([]);
    await act(async () => opened());
    await waitFor(() => expect(said).toEqual(["check", "stop"]));
  });

  it("says when it hears nothing at all, with the way to Windows' microphone settings", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const api = await atMic();
    await waitFor(() => expect(api.check_mic).toHaveBeenCalled());
    act(() => emit("mic.level", { level: 0 }));
    act(() => vi.advanceTimersByTime(6_000));
    expect(screen.getByText("Evra hasn't heard anything yet.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Open microphone settings" }));
    expect(api.open_mic_settings).toHaveBeenCalled();
    act(() => emit("mic.level", { level: 0.3 })); // a sound after all
    expect(screen.queryByText("Evra hasn't heard anything yet.")).toBeNull();
  });

  it("says when the microphone can't be opened", async () => {
    await atMic({ check_mic: vi.fn(async () => ({ ok: false, reason: "mic" as const, error: "x", hint: "" })) });
    expect(await screen.findByText("Evra couldn't open this microphone.")).toBeInTheDocument();
    expect(screen.queryByText("Listening…")).toBeNull();
  });

  it("goes back to the name", async () => {
    await atMic();
    await userEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(await screen.findByRole("heading", { level: 1, name: "What should Evra call you?" })).toBeInTheDocument();
  });
});

describe("setting up, then the app", () => {
  it("tracks the whole way in the rail and opens the app, by name, at the end", async () => {
    const api = await atSetup();
    expect(within(screen.getByRole("list", { name: "Setup" })).getAllByRole("listitem")).toHaveLength(7);
    const go = await screen.findByRole("button", { name: "Set up Best" });
    expect(current()).toBe("Choose a setup");
    await userEvent.click(go);
    act(() => emit("setup.state", run()));
    expect(current()).toBe("Download");
    act(() => emit("setup.state", run({ state: "done", result: { speech: true, search: true } })));
    expect(current()).toBe("Ready to record");
    expect(screen.getByRole("heading", { level: 1, name: "Evra is ready, Sam" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Open Evra" }));
    expect(api.open_app).toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Opening Evra…" })).toBeDisabled();
  });

  it("opens the app at once when setup is put off", async () => {
    const api = await atSetup();
    await userEvent.click(screen.getByRole("button", { name: "Set up later" }));
    expect(api.skip_setup).toHaveBeenCalled();
    await waitFor(() => expect(api.open_app).toHaveBeenCalled());
    expect(screen.getByRole("button", { name: "Opening Evra…" })).toBeDisabled();
  });

  it("goes back to the microphone from the choices", async () => {
    await atSetup();
    await userEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Can Evra hear you?" })).toBeInTheDocument();
  });

  it("stays, and says so, when the app's window doesn't open", async () => {
    const api = await atSetup({ open_app: vi.fn(async () => ({ ok: false })) });
    await userEvent.click(screen.getByRole("button", { name: "Set up later" }));
    expect(await screen.findByText("Evra's main window didn't open.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Set up later" })).toBeEnabled();
    await userEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(api.open_app).toHaveBeenCalledTimes(2);
  });

  it("says so when Python couldn't open the window after all", async () => {
    await atSetup();
    await userEvent.click(screen.getByRole("button", { name: "Set up later" }));
    act(() => emit("window.failed", {}));
    expect(await screen.findByText("Evra's main window didn't open.")).toBeInTheDocument();
  });
});
