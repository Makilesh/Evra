import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { emit, setApiForTests, type EvraApi, type VoiceReply, type VoiceState } from "@/bridge";
import { SettingsView } from "@/components/SettingsView";
import { SETTINGS, VOICES, VOICES_MISSING, makeFakeApi } from "@/test/fakeApi";

afterEach(() => setApiForTests(null));

const MB = 1_000_000;

/** Settings as it opens, with the voices as `voices` says: the row reads them itself. */
async function open(voices: VoiceState, overrides: Partial<EvraApi> = {}) {
  const api = makeFakeApi({ voice_state: vi.fn(async () => voices), ...overrides });
  setApiForTests(api);
  const page = render(
    <SettingsView
      appName="Evra"
      settings={SETTINGS}
      noteModels={{ ok: true, models: ["gemma4:12b"] }}
      error=""
      onTheme={vi.fn()}
      onOwnerName={vi.fn()}
      onWebAnswers={vi.fn()}
      onReminders={vi.fn()}
      onNoteModel={vi.fn()}
      onLoadModels={vi.fn()}
      onOpenFolder={vi.fn(async () => true)}
      setupRun={null}
      onOpenSetup={vi.fn()}
      onClose={vi.fn()}
    />,
  );
  const row = await screen.findByRole("region", { name: "Talk" });
  return { api, row: within(row), ...page };
}

const tell = (state: Partial<VoiceState>, from = VOICES) => act(() => emit("voice.state", { ...from, ...state }));
const downloading = (download: Partial<VoiceState["download"]>) =>
  tell({ download: { ...VOICES_MISSING.download, ...download } }, VOICES_MISSING);
const failed = (reason: string) => act(() => emit("voice.failed", { reason }));

function promised<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((done) => (resolve = done));
  return { promise, resolve };
}

describe("before the voices are downloaded", () => {
  it("says so and downloads them when asked, with the size the state gives", async () => {
    const { api, row } = await open({ ...VOICES_MISSING, download_mb: 97 });
    expect(row.getByText("Evra's voice, for talking with it. The voices run on this PC.")).toBeInTheDocument();
    expect(row.getByText("The voices aren't downloaded yet.")).toBeInTheDocument();
    expect(row.queryByRole("radio")).toBeNull();
    expect(api.download_voices).not.toHaveBeenCalled();
    await userEvent.click(row.getByRole("button", { name: "Download voices (97 MB)" }));
    expect(api.download_voices).toHaveBeenCalledTimes(1);
  });

  it("shows how far a download is, and stops it", async () => {
    const { api, row } = await open(VOICES_MISSING);
    downloading({ state: "running", done: 41 * MB, total: 103 * MB });
    expect(row.getByText("41 MB of 103 MB")).toBeInTheDocument();
    expect(row.getByRole("progressbar", { name: "Voices download" })).toHaveAttribute("aria-valuenow", "39");
    await userEvent.click(row.getByRole("button", { name: "Stop" }));
    expect(api.stop_voice_download).toHaveBeenCalledTimes(1);
    downloading({ state: "stopping", done: 41 * MB, total: 103 * MB });
    const stopping = row.getByRole("button", { name: "Stopping…" });
    expect(stopping).toHaveAttribute("aria-disabled", "true");
    await userEvent.click(stopping);
    expect(api.stop_voice_download).toHaveBeenCalledTimes(1);
    expect(api.download_voices).not.toHaveBeenCalled();
  });

  it.each([
    ["offline", "Couldn't reach the download. Check your internet connection."],
    ["disk", "Not enough disk space for the voices."],
    ["checksum", "The download was damaged. Try again."],
    ["error", "The download stopped unexpectedly. Try again."],
  ] as const)("says why it failed (%s), and tries again", async (reason, words) => {
    const { api, row } = await open(VOICES_MISSING);
    downloading({ state: "failed", done: 41 * MB, total: 103 * MB, reason });
    expect(row.getByRole("alert")).toHaveTextContent(words);
    await userEvent.click(row.getByRole("button", { name: "Try again" }));
    expect(api.download_voices).toHaveBeenCalledTimes(1);
  });

  it("keeps the focus from Download to Stop to the chosen voice", async () => {
    const { row } = await open(VOICES_MISSING);
    await userEvent.click(row.getByRole("button", { name: /^Download voices/ }));
    downloading({ state: "running", done: 0, total: 103 * MB });
    expect(row.getByRole("button", { name: "Stop" })).toHaveFocus();
    tell({ voice: "voice-3" });
    expect(row.getByRole("radio", { name: "Voice 3" })).toHaveFocus();
  });

  it("leaves the focus alone when it was elsewhere", async () => {
    const { row } = await open(VOICES_MISSING);
    await userEvent.click(row.getByRole("button", { name: /^Download voices/ }));
    downloading({ state: "running", total: 103 * MB });
    const name = screen.getByRole("textbox", { name: "Your name" });
    await userEvent.click(name);
    tell({});
    expect(name).toHaveFocus();
  });

  it("doesn't stop the download it just started when Enter is held", async () => {
    const { api, row } = await open(VOICES_MISSING);
    act(() => row.getByRole("button", { name: /^Download voices/ }).focus());
    await userEvent.keyboard("{Enter}");
    expect(api.download_voices).toHaveBeenCalledTimes(1);
    downloading({ state: "running", total: 103 * MB });
    // a key held sends keydown again and again, and the button would be pressed by each
    expect(fireEvent.keyDown(row.getByRole("button", { name: "Stop" }), { key: "Enter", repeat: true })).toBe(false);
  });

  it("says 0 MB before anything has come", async () => {
    const { row } = await open(VOICES_MISSING);
    downloading({ state: "running", done: 0, total: 103 * MB });
    expect(row.getByText("0 MB of 103 MB")).toBeInTheDocument();
  });

  it.each([
    ["Download", /^Download voices/, VOICES_MISSING.download],
    ["Try again", "Try again", { state: "failed", done: 0, total: 0, reason: "offline" }],
  ] as const)("doesn't stop the download that a double click on %s began", async (_, name, download) => {
    const { api, row } = await open({ ...VOICES_MISSING, download });
    vi.mocked(api.download_voices).mockImplementation(async () => {
      emit("voice.state", { ...VOICES_MISSING, download: { state: "running", done: 0, total: 0, reason: "" } });
      return { ok: true };
    });
    const button = row.getByRole("button", { name });
    fireEvent.click(button, { detail: 1 });
    expect(await row.findByRole("button", { name: "Stop" })).toBe(button);
    fireEvent.click(button, { detail: 2 }); // the browser counts the clicks of a double click
    await act(async () => {}); // a stop would be asked for by now
    expect(api.download_voices).toHaveBeenCalledTimes(1);
    expect(api.stop_voice_download).not.toHaveBeenCalled();
  });

  it("keeps its one row, the line left and the button right, in every state", async () => {
    const { row } = await open(VOICES_MISSING);
    const button = row.getByRole("button", { name: /^Download voices/ });
    const box = button.parentElement!;
    const place = () => ["flex", "items-center", "gap-4", "px-4", "py-3"].filter((name) => box.classList.contains(name));
    expect(box).toHaveClass("bg-band");
    expect(place()).toHaveLength(5);
    expect(box.lastElementChild).toBe(button);
    downloading({ state: "running", total: 103 * MB });
    expect(row.getByRole("button", { name: "Stop" }).parentElement).toBe(box);
    expect(place()).toHaveLength(5);
    downloading({ state: "failed", reason: "error" });
    expect(place()).toHaveLength(5);
  });

  it("reads out the start, a stop and the end, never the progress", async () => {
    const { row } = await open(VOICES_MISSING);
    const status = row.getByRole("status");
    expect(status).toBeEmptyDOMElement();
    downloading({ state: "running", done: 1 * MB, total: 103 * MB });
    expect(status).toHaveTextContent("Downloading the voices.");
    downloading({ state: "running", done: 50 * MB, total: 103 * MB });
    expect(status).toHaveTextContent(/^Downloading the voices\.$/);
    downloading({ state: "idle" });
    expect(status).toHaveTextContent("Download stopped.");
    tell({});
    expect(status).toBeInTheDocument();
    expect(status).toHaveTextContent("The voices are ready.");
  });
});

describe("choosing a voice", () => {
  it("offers the voices the state names, the chosen one ticked, and saves another at once", async () => {
    const { api, row } = await open(VOICES);
    const group = within(row.getByRole("radiogroup", { name: "Voice" }));
    expect(group.getAllByRole("radio")).toHaveLength(4);
    expect(group.getByRole("radio", { name: "Voice 1" })).toBeChecked();
    await userEvent.click(group.getByRole("radio", { name: "Voice 2" }));
    expect(group.getByRole("radio", { name: "Voice 2" })).toBeChecked();
    expect(api.set_voice).toHaveBeenCalledWith("voice-2");
    expect(api.play_voice).not.toHaveBeenCalled();
    tell({ voice: "voice-2" });
    expect(group.getByRole("radio", { name: "Voice 2" })).toBeChecked();
  });

  it("saves quick choices in the order they were made, showing the last", async () => {
    const first = promised<{ ok: boolean }>();
    const set_voice = vi.fn(async () => ({ ok: true })).mockImplementationOnce(() => first.promise);
    const { row } = await open(VOICES, { set_voice });
    await userEvent.click(row.getByRole("radio", { name: "Voice 2" }));
    await userEvent.click(row.getByRole("radio", { name: "Voice 3" }));
    expect(set_voice).toHaveBeenCalledTimes(1);
    tell({ voice: "voice-2" }); // the first one saved
    expect(row.getByRole("radio", { name: "Voice 3" })).toBeChecked();
    await act(async () => first.resolve({ ok: true }));
    await waitFor(() => expect(set_voice).toHaveBeenLastCalledWith("voice-3"));
    expect(row.getByRole("radio", { name: "Voice 3" })).toBeChecked();
  });

  it("says when a choice couldn't be saved, and keeps it", async () => {
    const { row } = await open(VOICES, { set_voice: vi.fn(async () => ({ ok: false, reason: "not_saved" as const })) });
    await userEvent.click(row.getByRole("radio", { name: "Voice 2" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't save that change.");
    expect(row.getByRole("radio", { name: "Voice 2" })).toBeChecked();
  });

  it("takes back a choice refused for another reason, and doesn't say it applies", async () => {
    const answer = promised<{ ok: boolean; reason: "unknown" }>();
    const { row } = await open(VOICES, { set_voice: vi.fn(() => answer.promise) });
    await userEvent.click(row.getByRole("radio", { name: "Voice 2" }));
    expect(row.getByRole("radio", { name: "Voice 2" })).toBeChecked();
    await act(async () => answer.resolve({ ok: false, reason: "unknown" }));
    expect(row.getByRole("radio", { name: "Voice 1" })).toBeChecked();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("has only the voices in the group, the play buttons beside it", async () => {
    const { row } = await open(VOICES);
    const group = row.getByRole("radiogroup", { name: "Voice" });
    expect(within(group).getAllByRole("radio")).toHaveLength(4);
    expect(within(group).queryByRole("button")).toBeNull();
    const names = row.getAllByRole("button").map((button) => button.getAttribute("aria-label"));
    expect(names).toEqual(["Play Voice 1", "Play Voice 2", "Play Voice 3", "Play Voice 4"]);
  });

  it("starts Talk in General for now, and says why not in My meetings", async () => {
    const { api, row } = await open(VOICES);
    const group = within(row.getByRole("radiogroup", { name: "Talk starts in" }));
    const meetings = group.getByRole("radio", { name: "My meetings" });
    expect(group.getByRole("radio", { name: "General" })).toBeChecked();
    expect(meetings).toBeDisabled();
    expect(meetings).toHaveAccessibleDescription("A talk can't use your meetings yet.");
    expect(row.getByText("A talk can't use your meetings yet.")).toBeVisible();
    await userEvent.click(meetings);
    expect(api.set_talk_starts_in).not.toHaveBeenCalled();
  });

  it("goes back to General when My meetings was chosen before", async () => {
    const { api, row } = await open({ ...VOICES, starts_in: "meetings" });
    await userEvent.click(row.getByRole("radio", { name: "General" }));
    expect(api.set_talk_starts_in).toHaveBeenCalledWith("general");
  });
});

describe("hearing a voice", () => {
  it("plays without choosing, and its button stops it", async () => {
    const { api, row } = await open(VOICES);
    await userEvent.click(row.getByRole("button", { name: "Play Voice 2" }));
    expect(api.play_voice).toHaveBeenCalledWith("voice-2");
    expect(api.set_voice).not.toHaveBeenCalled();
    expect(row.getByRole("radio", { name: "Voice 1" })).toBeChecked();
    tell({ playing: "voice-2" });
    const stop = row.getByRole("button", { name: "Stop Voice 2" });
    expect(stop).toHaveFocus();
    expect(row.getByRole("button", { name: "Play Voice 1" })).toBeInTheDocument();
    await userEvent.click(stop);
    expect(api.stop_voice).toHaveBeenCalledTimes(1);
    tell({ playing: "" });
    expect(row.getByRole("button", { name: "Play Voice 2" })).toBeInTheDocument();
  });

  const NO_SPEAKER = "Couldn't play the voice. Check your speaker in Windows.";

  it("keeps a failure's words whichever of its two events comes first, until the next press", async () => {
    const { row } = await open(VOICES);
    // the state first
    tell({ playing: "voice-2" });
    tell({ playing: "" });
    failed("no_speaker");
    expect(row.getByText(NO_SPEAKER)).toHaveAttribute("role", "status");
    await userEvent.click(row.getByRole("button", { name: "Play Voice 2" }));
    expect(row.queryByText(NO_SPEAKER)).toBeNull();
    // the failure first: it doesn't say what plays, and the state after it doesn't clear it
    tell({ playing: "voice-2" });
    failed("no_speaker");
    expect(row.getByRole("button", { name: "Stop Voice 2" })).toBeInTheDocument();
    tell({ playing: "" });
    expect(row.getByText(NO_SPEAKER)).toBeInTheDocument();
    expect(row.getByRole("button", { name: "Play Voice 2" })).toBeInTheDocument();
  });

  it("says so when a voice couldn't be made", async () => {
    const { row } = await open(VOICES);
    failed("error");
    expect(row.getByText("Couldn't play the voice. Try again.")).toBeInTheDocument();
  });

  it("waits for a recording to end", async () => {
    const { row } = await open(VOICES, { play_voice: vi.fn(async () => ({ ok: false, reason: "recording" as const })) });
    await userEvent.click(row.getByRole("button", { name: "Play Voice 1" }));
    expect(await row.findByText("You can hear a voice once the recording or talk ends.")).toBeInTheDocument();
  });
});

describe("a play refused", () => {
  it("offers the download when the voices are gone", async () => {
    const { api, row } = await open(VOICES, {
      play_voice: vi.fn(async () => ({ ok: false, reason: "not_ready" as const })),
    });
    vi.mocked(api.voice_state).mockResolvedValue(VOICES_MISSING);
    await userEvent.click(row.getByRole("button", { name: "Play Voice 1" }));
    expect(await row.findByRole("button", { name: "Download voices (103 MB)" })).toBeInTheDocument();
    tell({}); // downloaded again: nothing is left to say about that play
    expect(row.queryByText(/Couldn't play/)).toBeNull();
  });

  it("says nothing when a later press has taken over", async () => {
    const first = promised<{ ok: boolean; reason: "recording" }>();
    const play_voice = vi.fn(async (): Promise<VoiceReply> => ({ ok: true })).mockImplementationOnce(() => first.promise);
    const { row } = await open(VOICES, { play_voice });
    await userEvent.click(row.getByRole("button", { name: "Play Voice 1" }));
    await userEvent.click(row.getByRole("button", { name: "Play Voice 2" }));
    await act(async () => first.resolve({ ok: false, reason: "recording" }));
    await waitFor(() => expect(play_voice).toHaveBeenLastCalledWith("voice-2"));
    expect(row.queryByText("You can hear a voice once the recording or talk ends.")).toBeNull();
  });
});

describe("opening and leaving", () => {
  it("never lets a late answer replace a newer state", async () => {
    const late = promised<VoiceState>();
    setApiForTests(makeFakeApi());
    const opening = open(VOICES, { voice_state: vi.fn(() => late.promise) });
    tell({ voice: "voice-4" });
    const { row } = await opening;
    await act(async () => late.resolve(VOICES_MISSING));
    expect(row.getByRole("radio", { name: "Voice 4" })).toBeChecked();
  });

  it("stops a sample when the page is left, after a play still on its way", async () => {
    const playing = promised<{ ok: boolean }>();
    const { api, row, unmount } = await open(VOICES, { play_voice: vi.fn(() => playing.promise) });
    await userEvent.click(row.getByRole("button", { name: "Play Voice 2" }));
    unmount();
    expect(api.stop_voice).not.toHaveBeenCalled(); // Python could take it before the play
    playing.resolve({ ok: true });
    await waitFor(() => expect(api.stop_voice).toHaveBeenCalledTimes(1));
  });

  it("asks nothing of Python when no voice was played", async () => {
    const { api, unmount } = await open(VOICES);
    unmount();
    await act(async () => {});
    expect(api.stop_voice).not.toHaveBeenCalled();
  });
});
