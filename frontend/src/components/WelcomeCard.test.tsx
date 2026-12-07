import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  emit,
  setApiForTests,
  type CheckSetupReply,
  type EvraApi,
  type SetupRun,
  type SetupStep,
  type Theme,
} from "@/bridge";
import { WelcomeCard } from "@/components/WelcomeCard";
import { SETUP_CHECK, makeFakeApi } from "@/test/fakeApi";
import { useSetup } from "@/useSetup";

const NOT_SET_UP = { done: false, profile: "", run: null, check: null };

// Windows asks for less motion unless a test says otherwise: Get started then takes the cover away
// at once, and the card leaves at once (jsdom runs no animations to wait for).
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
});

interface Hooks {
  /** The name the app has saved, as App passes it from its settings. */
  name?: string;
  onTheme?: (theme: Theme) => void;
  onNamed?: (name: string) => void;
  onClosed?: () => void;
}

// The card as App shows it: with the app's setup, and the name and theme from its settings.
function Harness({ name = "", onTheme, onNamed = () => undefined, onClosed = () => undefined }: Hooks) {
  const setup = useSetup();
  const [theme, setTheme] = useState<Theme>("light");
  if (!setup.state.loaded) return null;
  return (
    <WelcomeCard
      setup={setup}
      name={name}
      theme={theme}
      onTheme={(next) => {
        setTheme(next);
        onTheme?.(next);
      }}
      onNamed={onNamed}
      onClosed={onClosed}
    />
  );
}

function open(overrides: Partial<EvraApi> = {}, hooks: Hooks = {}) {
  const api = makeFakeApi({ setup_state: vi.fn(async () => NOT_SET_UP), ...overrides });
  setApiForTests(api);
  render(<Harness {...hooks} />);
  return api;
}

async function begin(overrides: Partial<EvraApi> = {}, hooks: Hooks = {}) {
  const api = open(overrides, hooks);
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

async function atSetup(overrides: Partial<EvraApi> = {}, hooks: Hooks = {}) {
  const api = await begin(overrides, hooks);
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

const STEPS = [step({ id: "speech", kind: "speech", state: "active", total: 740_000_000 }), step({ id: "check", kind: "check" })];

function run(fields: Partial<SetupRun> = {}): SetupRun {
  return { state: "running", profile: "best", steps: STEPS, failure: null, result: {}, ...fields };
}

describe("the card", () => {
  it("is a dialog over the app", async () => {
    open();
    const card = await screen.findByRole("dialog", { name: "Welcome to Evra" });
    expect(card).toHaveAttribute("aria-modal", "true");
    expect(within(card).getByRole("button", { name: "Get started" })).toBeInTheDocument();
  });
});

describe("the cover", () => {
  it("opens on the app's name and the way in, with Get started focused", async () => {
    open();
    const name = await screen.findByRole("heading", { level: 1, name: "Evra" });
    // drawn in the app icon's brush lettering, as the rail's name is, and read out as the name
    expect(within(name).getByRole("img", { name: "Evra" })).toHaveAttribute("fill", "currentColor");
    for (const way of ["Tell Evra your name", "Check your microphone", "Set up the AI that writes your notes"]) {
      expect(screen.getByText(way)).toBeInTheDocument();
    }
    expect(screen.getByRole("button", { name: "Get started" })).toHaveFocus();
    expect(screen.queryByRole("list", { name: "Setup" })).toBeNull();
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
});

describe("your name", () => {
  it("is asked first, saved tidied, and the microphone comes next", async () => {
    const onNamed = vi.fn();
    const api = await begin({}, { onNamed });
    expect(nameField()).toHaveFocus();
    await userEvent.type(nameField(), "  Sam   Rivera ");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(api.set_owner_name).toHaveBeenCalledWith("Sam Rivera");
    expect(await screen.findByRole("heading", { level: 1, name: "Can Evra hear you?" })).toBeInTheDocument();
    expect(onNamed).toHaveBeenCalledWith("Sam Rivera"); // the app behind reads it too
    expect(current()).toBe("Your microphone");
  });

  it("can be left empty: Evra then calls no one by name", async () => {
    const api = await begin();
    await userEvent.keyboard("{Enter}");
    expect(api.set_owner_name).toHaveBeenCalledWith("");
    expect(await screen.findByRole("heading", { level: 1, name: "Can Evra hear you?" })).toBeInTheDocument();
  });

  it("starts from the name saved before, and stays when the name can't be saved", async () => {
    await begin({ set_owner_name: vi.fn(async () => ({ ok: false })) }, { name: "Priya" });
    expect(nameField()).toHaveValue("Priya");
    await userEvent.type(nameField(), "{Enter}");
    expect(await screen.findByText("Evra couldn't save your name. Try again.")).toBeInTheDocument();
    expect(nameField()).toHaveAttribute("aria-invalid", "true");
  });

  it("offers the name Windows has, selected, when none is saved", async () => {
    const api = await begin({ guess_owner_name: vi.fn(async () => ({ name: "Sam Rivera" })) });
    await waitFor(() => expect(nameField()).toHaveValue("Sam Rivera"));
    const field = nameField() as HTMLInputElement;
    expect([field.selectionStart, field.selectionEnd]).toEqual([0, 10]); // typing replaces it
    expect(
      screen.getByText("This is your name in Windows. Keep it or change it: it stays on this PC."),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(api.set_owner_name).toHaveBeenCalledWith("Sam Rivera");
  });

  it("never asks Windows for a name when one is saved", async () => {
    const api = await begin({ guess_owner_name: vi.fn(async () => ({ name: "Sam Rivera" })) }, { name: "Priya" });
    expect(nameField()).toHaveValue("Priya");
    await userEvent.keyboard("{Enter}");
    await screen.findByRole("heading", { level: 1, name: "Can Evra hear you?" });
    expect(api.guess_owner_name).not.toHaveBeenCalled();
    expect(api.set_owner_name).toHaveBeenCalledWith("Priya");
  });

  it("never puts Windows' name over one being typed", async () => {
    let answer: (reply: { name: string }) => void = () => undefined;
    const api = await begin({
      guess_owner_name: vi.fn(() => new Promise<{ name: string }>((resolve) => (answer = resolve))),
    });
    await waitFor(() => expect(api.guess_owner_name).toHaveBeenCalled());
    await userEvent.type(nameField(), "Sa");
    await act(async () => answer({ name: "Sam Rivera" }));
    await userEvent.type(nameField(), "m");
    expect(nameField()).toHaveValue("Sam");
    expect(screen.getByText("It stays on this PC. You can change it in Settings.")).toBeInTheDocument();
  });

  it("never brings Windows' name back once it was cleared", async () => {
    const api = await begin({ guess_owner_name: vi.fn(async () => ({ name: "Sam Rivera" })) });
    await waitFor(() => expect(nameField()).toHaveValue("Sam Rivera"));
    await userEvent.clear(nameField()); // on a shared PC, Windows' name may be someone else's
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    await screen.findByRole("heading", { level: 1, name: "Can Evra hear you?" });
    await userEvent.click(screen.getByRole("button", { name: "Back" }));
    await screen.findByRole("heading", { level: 1, name: "What should Evra call you?" });
    await act(async () => undefined); // a second answer from Windows would have come by now
    expect(nameField()).toHaveValue("");
    expect(api.guess_owner_name).toHaveBeenCalledTimes(1);
  });

  it("offers the theme beside it", async () => {
    const onTheme = vi.fn();
    await begin({}, { onTheme });
    await userEvent.click(screen.getByRole("radio", { name: "Dark" }));
    expect(onTheme).toHaveBeenCalledWith("dark"); // the app applies and saves it
    expect(screen.getByRole("radio", { name: "Dark" })).toBeChecked();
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
  it("heads the setup rail with the app's drawn name, as the app's own rail is", async () => {
    await atSetup();
    const rail = screen.getByRole("list", { name: "Setup" }).closest("aside")!;
    expect(within(rail).getByRole("img", { name: "Evra" })).toHaveAttribute("fill", "currentColor");
    expect(within(rail).getByText("Everything stays on this PC")).toBeInTheDocument();
  });

  it("follows setup in the rail, from looking at the PC to ready to record", async () => {
    let answer: (reply: CheckSetupReply) => void = () => undefined;
    await atSetup({ check_setup: vi.fn(() => new Promise<CheckSetupReply>((resolve) => (answer = resolve))) });
    expect(within(screen.getByRole("list", { name: "Setup" })).getAllByRole("listitem")).toHaveLength(7);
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

  it("leaves for the app, by name, when setup is done", async () => {
    const onClosed = vi.fn();
    const api = await atSetup({}, { onClosed });
    await userEvent.click(await screen.findByRole("button", { name: "Set up Best" }));
    act(() => emit("setup.state", run({ state: "done", result: { speech: true, search: true } })));
    // the name saved on the card, before the app behind has read it again
    expect(screen.getByRole("heading", { level: 1, name: "Evra is ready, Sam" })).toBeInTheDocument();
    expect(api.setup_state).toHaveBeenCalledTimes(1);
    await userEvent.click(screen.getByRole("button", { name: "Start using Evra" }));
    await waitFor(() => expect(onClosed).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(api.setup_state).toHaveBeenCalledTimes(2)); // Python saved it: read again
  });

  it("leaves for the app once setup is put off, on a timer when no animation ends", async () => {
    motion(false);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const onClosed = vi.fn();
    const api = await atSetup({}, { onClosed });
    await userEvent.click(screen.getByRole("button", { name: "Set up later" }));
    expect(api.skip_setup).toHaveBeenCalled();
    const card = screen.getByRole("dialog", { name: "Welcome to Evra" });
    await waitFor(() => expect(card).toHaveAttribute("inert")); // leaving: nothing on it answers twice
    expect(onClosed).not.toHaveBeenCalled(); // the scrim fades first
    act(() => vi.advanceTimersByTime(400)); // jsdom runs no animations: the timer closes it
    expect(onClosed).toHaveBeenCalledTimes(1);
    act(() => vi.advanceTimersByTime(1_000));
    expect(onClosed).toHaveBeenCalledTimes(1);
  });

  it("goes back to the microphone from the choices", async () => {
    await atSetup();
    await userEvent.click(screen.getByRole("button", { name: "Back" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Can Evra hear you?" })).toBeInTheDocument();
  });
});
