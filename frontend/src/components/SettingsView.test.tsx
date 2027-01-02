import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { setApiForTests, type NoteModels, type SetupRun } from "@/bridge";
import { SettingsView } from "@/components/SettingsView";
import { strings } from "@/strings";
import { SETTINGS, VOICES, VOICES_MISSING, makeFakeApi } from "@/test/fakeApi";

beforeEach(() => setApiForTests(makeFakeApi()));
afterEach(() => setApiForTests(null));

function view(extra: Partial<Parameters<typeof SettingsView>[0]> = {}) {
  const props = {
    appName: "Evra",
    settings: SETTINGS,
    noteModels: { ok: true, models: ["gemma4:12b", "qwen3.5:9b"] } as NoteModels | null,
    error: "",
    onTheme: vi.fn(),
    onOwnerName: vi.fn(),
    onWebAnswers: vi.fn(),
    onReminders: vi.fn(),
    onNoteModel: vi.fn(),
    onLoadModels: vi.fn(),
    onOpenFolder: vi.fn(async () => true),
    setupRun: null as SetupRun | null,
    onOpenSetup: vi.fn(),
    onClose: vi.fn(),
    ...extra,
  };
  return { props, ...render(<SettingsView {...props} />) };
}

it("opens with focus on its heading", () => {
  view();
  expect(screen.getByRole("heading", { level: 1, name: "Settings" })).toHaveFocus();
});

it("offers Light, Dark and Match Windows, with the current theme chosen", async () => {
  const { props } = view();
  expect(screen.getAllByRole("radio")).toHaveLength(3);
  expect(screen.getByRole("radio", { name: "Light" })).toBeChecked();
  expect(screen.getByRole("radio", { name: "Dark" })).not.toBeChecked();
  await userEvent.click(screen.getByRole("radio", { name: "Dark" }));
  expect(props.onTheme).toHaveBeenCalledWith("dark");
  await userEvent.click(screen.getByRole("radio", { name: "Match Windows" }));
  expect(props.onTheme).toHaveBeenCalledWith("system");
});

it("lists the models in Ollama, marks the recommended one and saves a choice", async () => {
  const { props } = view();
  expect(props.onLoadModels).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("option", { name: "gemma4:12b (recommended)" })).toBeInTheDocument();
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Note model" }), "qwen3.5:9b");
  expect(props.onNoteModel).toHaveBeenCalledWith("qwen3.5:9b");
});

it("waits for Ollama before the model can be changed", () => {
  view({ noteModels: null });
  expect(screen.getByRole("combobox", { name: "Note model" })).toBeDisabled();
  expect(screen.getByText("Looking for models in Ollama…")).toBeInTheDocument();
});

it("says why the model can't be changed while Ollama is quiet, and checks again", async () => {
  const { props } = view({ noteModels: { ok: false, models: [] } });
  expect(screen.getByRole("combobox", { name: "Note model" })).toBeDisabled();
  expect(screen.getByText(/Ollama isn't answering/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Check again" }));
  expect(props.onLoadModels).toHaveBeenCalledTimes(2);
});

it("says how to install a note model that isn't in Ollama", () => {
  view({ noteModels: { ok: true, models: ["qwen3.5:9b"] } });
  expect(screen.getByText(/gemma4:12b isn't installed in Ollama/)).toHaveTextContent("ollama pull gemma4:12b");
});

it("shows where meetings are kept and opens the folder", async () => {
  const { props } = view();
  expect(screen.getByText("D:\\Evra\\.data\\data")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Open folder" }));
  expect(props.onOpenFolder).toHaveBeenCalled();
  expect(screen.queryByRole("alert")).toBeNull();
});

it("says when the folder couldn't be opened", async () => {
  view({ onOpenFolder: vi.fn(async () => false) });
  await userEvent.click(screen.getByRole("button", { name: "Open folder" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't open the folder.");
});

it("shows the version and closes", async () => {
  const { props } = view();
  expect(screen.getByText("Evra 0.1.0")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Close settings" }));
  expect(props.onClose).toHaveBeenCalled();
});

it("reports a change that couldn't be saved", () => {
  view({ error: "Couldn't save that change. It applies until Evra closes." });
  expect(screen.getByRole("alert")).toHaveTextContent("Couldn't save that change.");
});

describe("AI models", () => {
  it("names the setup and its engine, and opens setup to change it", async () => {
    const { props } = view({ settings: { ...SETTINGS, setup_profile: "light", note_model: "qwen3.5:4b", engine: "managed" } });
    expect(screen.getByText("Light · qwen3.5:4b")).toBeInTheDocument();
    expect(screen.getByText("Evra's own AI engine")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Change setup" }));
    expect(props.onOpenSetup).toHaveBeenCalled();
  });

  it("offers setup when it was put off or no model was chosen, with no note model to pick", () => {
    const { unmount } = view({ settings: { ...SETTINGS, setup_profile: "later" } });
    expect(screen.getByText(/Not set up yet/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Set up AI models" })).toBeInTheDocument();
    expect(screen.queryByText("Note model")).toBeNull();
    unmount();
    view({ settings: { ...SETTINGS, setup_profile: "transcripts" } });
    expect(screen.getByText("Transcripts only: no AI model is set up.")).toBeInTheDocument();
    expect(screen.queryByText("Note model")).toBeNull();
  });

  it("shows a run going on, with its bytes, and the way back to it", () => {
    const run: SetupRun = {
      state: "running",
      profile: "best",
      steps: [
        { id: "engine", kind: "engine", model: "", state: "done", done: 554_000_000, total: 554_000_000, stage: "" },
        { id: "model:gemma4:12b", kind: "note_model", model: "gemma4:12b", state: "active", done: 2_000_000_000, total: 8_022_000_000, stage: "" },
        { id: "check", kind: "check", model: "", state: "waiting", done: 0, total: 0, stage: "" },
      ],
      failure: null,
      result: {},
    };
    view({ setupRun: run });
    expect(screen.getByText("Setting up Best… 2.6 GB of 8.6 GB")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Show setup" })).toBeInTheDocument();
  });

  it("words the model list for Evra's own engine", () => {
    view({ settings: { ...SETTINGS, engine: "managed" }, noteModels: { ok: false, models: [] } });
    expect(screen.getByText(/Evra's AI engine isn't answering/)).toBeInTheDocument();
    expect(screen.queryByText(/Start Ollama/)).toBeNull();
  });

  it("says a missing model of Evra's engine is set up here, not pulled", () => {
    view({ settings: { ...SETTINGS, engine: "managed" }, noteModels: { ok: true, models: ["qwen3.5:9b"] } });
    expect(screen.getByText("gemma4:12b isn't downloaded. Set up AI models to get it.")).toBeInTheDocument();
    expect(screen.queryByText(/ollama pull/)).toBeNull();
  });
});

describe("your name", () => {
  it("is saved tidied when the owner leaves the field, and not when nothing changed", async () => {
    const { props } = view({ settings: { ...SETTINGS, owner_name: "Sam" } });
    const field = screen.getByRole("textbox", { name: "Your name" });
    expect(field).toHaveValue("Sam");
    await userEvent.click(field);
    await userEvent.tab();
    expect(props.onOwnerName).not.toHaveBeenCalled();
    await userEvent.clear(field);
    await userEvent.type(field, "  Sam   Rivera ");
    await userEvent.tab();
    expect(props.onOwnerName).toHaveBeenCalledWith("Sam Rivera");
    expect(field).toHaveValue("Sam Rivera");
  });

  it("is saved on Enter, keeping the focus; Escape puts the saved name back", async () => {
    const { props } = view();
    const field = screen.getByRole("textbox", { name: "Your name" });
    await userEvent.type(field, "Priya{Enter}");
    expect(props.onOwnerName).toHaveBeenCalledWith("Priya");
    expect(field).toHaveFocus();
    await userEvent.type(field, " K{Escape}");
    expect(field).toHaveValue("");
    expect(props.onClose).not.toHaveBeenCalled();
  });
});

it("turns web answers on and off", async () => {
  const { props, rerender } = view();
  const toggle = screen.getByRole("switch", { name: strings.webAnswers });
  expect(toggle).toHaveAttribute("aria-checked", "false");
  await userEvent.click(toggle);
  expect(props.onWebAnswers).toHaveBeenCalledWith(true);
  rerender(<SettingsView {...props} settings={{ ...SETTINGS, web_answers: true }} />);
  expect(screen.getByRole("switch", { name: strings.webAnswers })).toHaveAttribute("aria-checked", "true");
  await userEvent.click(screen.getByRole("switch", { name: strings.webAnswers }));
  expect(props.onWebAnswers).toHaveBeenLastCalledWith(false);
});

describe("Talk", () => {
  it("comes after Web answers", async () => {
    view();
    await screen.findByRole("heading", { name: "Talk" });
    const rows = screen.getAllByRole("heading", { level: 2 }).map((heading) => heading.textContent);
    expect(rows.indexOf("Talk")).toBe(rows.indexOf("Web answers") + 1);
  });

  it("isn't offered with no AI model set up", async () => {
    const api = makeFakeApi({ voice_state: vi.fn(async () => VOICES) });
    setApiForTests(api);
    view({ settings: { ...SETTINGS, setup_profile: "transcripts" } });
    await screen.findByText(VOICES.credits[0]); // the voices are read by now
    expect(screen.queryByText("Talk")).toBeNull();
  });

  it("credits the voices in About once they are on this PC, not before", async () => {
    setApiForTests(makeFakeApi({ voice_state: vi.fn(async () => VOICES) }));
    const { unmount } = view();
    const about = within(screen.getByRole("region", { name: "About" }));
    expect(await about.findAllByRole("listitem")).toHaveLength(VOICES.credits.length);
    for (const credit of VOICES.credits) expect(about.getByText(credit)).toBeInTheDocument();
    unmount();
    setApiForTests(makeFakeApi({ voice_state: vi.fn(async () => VOICES_MISSING) }));
    view();
    await screen.findByText("The voices aren't downloaded yet.");
    expect(screen.queryByText(VOICES.credits[0])).toBeNull();
  });
});

it("saves each reminder setting on its own, a time only once it is left", async () => {
  const { props } = view();
  const time = screen.getByLabelText(strings.reminderTime);
  expect(time).toHaveValue("09:00");
  fireEvent.change(time, { target: { value: "08:30" } });
  expect(props.onReminders).not.toHaveBeenCalled();
  fireEvent.blur(time);
  expect(props.onReminders).toHaveBeenLastCalledWith({ remind_at: "08:30" });
  await userEvent.click(screen.getByRole("switch", { name: strings.keepInTray }));
  expect(props.onReminders).toHaveBeenLastCalledWith({ in_tray: false });
  await userEvent.click(screen.getByRole("switch", { name: strings.startWithWindows }));
  expect(props.onReminders).toHaveBeenLastCalledWith({ with_windows: true });
});
