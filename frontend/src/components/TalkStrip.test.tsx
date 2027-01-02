import { act, createEvent, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "@/App";
import { emit, setApiForTests, type EvraApi, type OpenChat, type TalkEnding, type TalkReply, type TalkState } from "@/bridge";
import { CHAT, SETTINGS, TODAY, VOICES, VOICES_MISSING, chatMessage, makeFakeApi, talkState } from "@/test/fakeApi";
import { QUESTION, chatList, chatRow, exchange, field, head, openAssistant, openChat, updated } from "@/test/assistantPage";

beforeEach(() => vi.setSystemTime(TODAY));
afterEach(() => {
  vi.useRealTimers();
  setApiForTests(null);
});

const ANSWERED = chatMessage({ id: "a1", kind: "answer", state: "answered", text: "It merges rankings." });
const SETTLED: OpenChat = { chat: CHAT, messages: [QUESTION, ANSWERED], meter: null };

/** Python's talk, as `talk_state` answers it. */
const python: { state: TalkState | null } = { state: null };
beforeEach(() => {
  python.state = null;
});
const withTalk = (overrides: Partial<EvraApi> = {}): Partial<EvraApi> => ({
  talk_state: vi.fn(async () => python.state),
  talk_start: vi.fn(async (chatId: string | null) => {
    python.state = talkState({ state: "opening", chat_id: chatId ?? "", mic: "" });
    return { ok: true, chat: { ...CHAT, id: chatId ?? "c9" } };
  }),
  ...overrides,
});

/** Python's state changes, and it says so. */
const tell = (fields: Partial<TalkState>) =>
  act(async () => {
    python.state = talkState(fields);
    emit("talk.state", python.state);
  });

const strip = () => screen.getByRole("region", { name: "Talk" });
/** Not by its name: Settings has a Talk row. */
const noStrip = () => expect(document.querySelector(".talk-strip")).toBeNull();
const talkButton = () => screen.getByRole("button", { name: "Talk" });
const button = (name: string | RegExp) => within(strip()).getByRole("button", { name });
const typeInstead = () => within(strip()).getByRole("textbox", { name: "Type instead" });
const region = () => screen.getByRole("status");

/** Chat c1 open, and the owner talking in it. */
async function talking(overrides: Partial<EvraApi> = {}, chat: OpenChat = SETTLED) {
  const api = await openChat(chat, withTalk(overrides));
  await userEvent.click(talkButton());
  await tell({});
  return api;
}

it("only the owner's press on Talk starts one, and the strip takes the box's place", async () => {
  const api = await openChat(SETTLED, withTalk());
  await userEvent.keyboard("{Control>}j{/Control}");
  expect(api.talk_start).not.toHaveBeenCalled();
  noStrip();
  talkButton().focus();
  await userEvent.keyboard("{Enter}");
  expect(api.talk_start).toHaveBeenCalledWith("c1", true, null);
  await tell({ state: "opening", mic: "" });
  expect(within(strip()).getByText("Starting")).toBeInTheDocument();
  expect(within(strip()).getByText("Turning the microphone on")).toBeInTheDocument();
  await tell({});
  expect(within(strip()).getByText("Listening")).toBeInTheDocument();
  expect(within(strip()).getByText("Microphone on: Headset (Jabra)")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Send" })).toBeNull();
  expect(talkButton).toThrow();
});

it("each state has its word, its line and its buttons, and only listening is dark", async () => {
  await talking();
  const names = () => within(strip()).getAllByRole("button").map((b) => b.textContent);
  expect(names()).toEqual(["End talk"]);
  expect(strip()).toHaveAttribute("data-state", "listening");
  expect(region()).toHaveTextContent(/^Listening$/);

  await tell({ state: "thinking" });
  expect(within(strip()).getByText("Microphone still on: keep talking if you weren't done")).toBeInTheDocument();
  expect(names()).toEqual(["SkipEsc", "End talk"]);
  expect(button("Skip")).toHaveAttribute("aria-keyshortcuts", "Escape");
  expect(strip()).toHaveAttribute("data-state", "thinking");
  expect(region()).toHaveTextContent(/^Thinking$/);

  await tell({ state: "speaking" });
  expect(within(strip()).getByText("Microphone ignored while Evra speaks")).toBeInTheDocument();
  expect(names()).toEqual(["Stop speakingEsc", "End talk"]);
  expect(region()).toHaveTextContent(/^Speaking$/);
});

it("the switch moves a talk to My meetings and back, and the box keeps the side", async () => {
  const api = await talking();
  const side = (name: string) => within(strip()).getByRole("radio", { name });
  expect(side("General")).toBeChecked();
  await userEvent.click(side("My meetings"));
  expect(api.talk_mode).toHaveBeenCalledWith("meetings");
  await tell({ mode: "meetings" });
  expect(side("My meetings")).toBeChecked();
  await userEvent.keyboard("{ArrowRight}");
  expect(api.talk_mode).toHaveBeenLastCalledWith("general");
});

it("a talk starts where Settings say, unless the box's switch was moved by hand", async () => {
  const api = await openChat(SETTLED, withTalk());
  await userEvent.click(screen.getByRole("radio", { name: "My meetings" }));
  await userEvent.click(talkButton());
  expect(api.talk_start).toHaveBeenCalledWith("c1", true, "meetings");
});

it("says that it looks in the meetings", async () => {
  await talking();
  await tell({ state: "thinking", searching: "meetings", mode: "meetings" });
  expect(strip()).toHaveTextContent("Looking in your meetings");
});

it("says what went wrong in a turn, and that is read out", async () => {
  await talking();
  await tell({ problem: "not_caught" });
  expect(within(strip()).getByText("Evra didn't catch that. Say it again, or type it.")).toBeInTheDocument();
  expect(region()).toHaveTextContent("Listening. Evra didn't catch that. Say it again, or type it.");
  await tell({ state: "thinking", problem: "no_speaker" });
  expect(strip()).toHaveTextContent("Evra couldn't speak, so its answer is only shown. Check your speaker in Windows.");
});

it("says that it searches the web, while it thinks and while it speaks", async () => {
  await talking();
  await tell({ state: "thinking", searching: "web" });
  expect(strip()).toHaveTextContent("Searching the web");
  expect(region()).toHaveTextContent("Searching the web");
  await tell({ state: "speaking", searching: "web" });
  expect(strip()).toHaveTextContent("Searching the web");
  await tell({ state: "speaking", searching: false });
  expect(strip()).not.toHaveTextContent("Searching the web");
});

it("the mark follows the level while listening, and it is never read out", async () => {
  await talking();
  const bars = () => [...strip().querySelectorAll<HTMLElement>(".talk-mark i")].map((bar) => bar.style.getPropertyValue("--h"));
  act(() => emit("talk.level", { level: 0.5 }));
  const loud = bars();
  expect(loud.some((h) => Number(h) > 0)).toBe(true);
  act(() => emit("talk.level", { level: 0 }));
  expect(bars()).not.toEqual(loud);
  expect(strip().querySelector(".talk-mark")).toHaveAttribute("aria-hidden", "true");
  expect(region()).toHaveTextContent(/^Listening$/);
  await tell({ state: "thinking" });
  expect(bars().every((h) => h === "")).toBe(true); // its own movement from here
});

it("Esc skips and stops from anywhere on the page, and does nothing while listening", async () => {
  const api = await talking();
  await userEvent.keyboard("{Escape}");
  expect(api.talk_skip).not.toHaveBeenCalled();
  expect(api.talk_end).not.toHaveBeenCalled();

  await tell({ state: "thinking" });
  await userEvent.type(typeInstead(), "Not that{Escape}");
  expect(api.talk_skip).toHaveBeenCalledTimes(1);
  expect(typeInstead()).toHaveValue("Not that"); // what was typed stays

  await tell({ state: "speaking" });
  act(() => within(head()).getByRole("button", { name: "Rename chat" }).focus());
  await userEvent.keyboard("{Escape}");
  expect(api.talk_skip).toHaveBeenCalledTimes(2);
  await userEvent.keyboard("{Escape}"); // again, before Python has answered
  expect(api.talk_skip).toHaveBeenCalledTimes(2);
});

it("Esc closes what is open first: the Chats panel, a title being renamed", async () => {
  const api = await talking();
  await tell({ state: "speaking" });
  await userEvent.click(within(head()).getByRole("button", { name: "Chats" }));
  expect(within(chatList()).getByRole("button", { name: "Close chats" })).toBeInTheDocument();
  await userEvent.keyboard("{Escape}");
  expect(within(chatList()).queryByRole("button", { name: "Close chats" })).toBeNull();
  await userEvent.click(within(head()).getByRole("button", { name: "Rename chat" }));
  await userEvent.keyboard("{Escape}");
  expect(api.talk_skip).not.toHaveBeenCalled();
  await userEvent.keyboard("{Escape}");
  expect(api.talk_skip).toHaveBeenCalledTimes(1);
});

it("the focus goes to the strip's field, stays in the strip, and comes back to the box", async () => {
  await talking();
  expect(typeInstead()).toHaveFocus();
  await tell({ state: "speaking" });
  await userEvent.click(button("Stop speaking"));
  await tell({}); // the button has gone
  expect(typeInstead()).toHaveFocus();
  await userEvent.click(button("End talk"));
  await tell({ state: "ended", ended: "owner" });
  expect(field()).toHaveFocus();
});

it("a talk that ends by itself leaves the focus where the owner is", async () => {
  await talking();
  const rename = within(head()).getByRole("button", { name: "Rename chat" });
  act(() => rename.focus());
  await tell({ state: "ended", ended: "silence" });
  expect(rename).toHaveFocus();
});

it("End talk shows as ending until Python says so", async () => {
  const api = await talking();
  await userEvent.click(button("End talk"));
  const ending = button("Ending…");
  expect(ending).toHaveAttribute("aria-disabled", "true");
  expect(within(strip()).getByText("Turning the microphone off")).toBeInTheDocument();
  expect(strip()).toHaveAttribute("data-state", "ending");
  await userEvent.click(ending);
  await tell({ state: "thinking" }); // told on the way
  expect(within(strip()).queryByRole("button", { name: "Skip" })).toBeNull();
  expect(api.talk_end).toHaveBeenCalledTimes(1);
  await tell({ state: "ended", ended: "owner" });
  noStrip();
});

const ENDINGS: [TalkEnding, string][] = [
  ["owner", "Talk ended."],
  ["silence", "Talk ended: nothing was said for two minutes."],
  ["recording", "Talk ended: a recording started."],
  ["mic", "Talk ended: the microphone went away."],
  ["model", "Talk ended: the AI model stopped answering."],
  ["recogniser", "Talk ended: speech recognition didn't start. Press Talk to try again."],
];

it.each(ENDINGS)("a talk that ended (%s) says so until the next question", async (ended, line) => {
  await talking();
  await tell({ state: "ended", ended });
  noStrip();
  expect(region()).toHaveTextContent(line);
  const shown = () => screen.queryAllByText(line).filter((el) => el.getAttribute("role") !== "status");
  expect(shown()).toHaveLength(1);
  await userEvent.type(field(), "Go on{Enter}");
  expect(shown()).toHaveLength(0);
});

const REFUSALS: [TalkReply, string][] = [
  [{ ok: false, reason: "recording" }, "You can talk once the recording ends."],
  [{ ok: false, reason: "note" }, "You can talk once the note is written."],
  [{ ok: false, reason: "busy", busy_chat: { id: "c2", title: "Launch plan" } }, 'Wait for the answer in "Launch plan", or stop it.'],
  [{ ok: false, reason: "busy" }, "Evra is busy with something else. Try again in a moment."],
  [{ ok: false, reason: "unknown" }, "That chat is gone."],
  [{ ok: false, reason: "no_model" }, "The Assistant needs an AI model, and none is set up."],
  [{ ok: false, reason: "no_speech_model" }, "Evra can't hear you yet: its speech models aren't downloaded. Get them with Change setup in Settings."],
  [{ ok: false, reason: "recogniser" }, "The talk couldn't start: speech recognition didn't load. Try again."],
  [{ ok: false, reason: "invalid" }, "The talk couldn't start. Try again."],
];

it.each(REFUSALS)("a talk that is refused says why: %o", async (reply, line) => {
  await openChat(SETTLED, withTalk({ talk_start: vi.fn(async () => reply) }));
  await userEvent.click(talkButton());
  expect(await screen.findByText(line)).toBeInTheDocument();
  noStrip();
});

it("a microphone that can't open gives the message and the fix a recording gives", async () => {
  const talk_start = vi.fn(async (): Promise<TalkReply> => ({ ok: false, reason: "mic", error: "microphone 'X' is not connected", hint: "Pick the microphone again." }));
  await openChat(SETTLED, withTalk({ talk_start }));
  await userEvent.click(talkButton());
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("microphone 'X' is not connected");
  expect(alert).toHaveTextContent("Pick the microphone again.");
  await userEvent.click(within(alert).getByRole("button", { name: "Dismiss" }));
  expect(screen.queryByRole("alert")).toBeNull();
});

it.each(["ended", "recording"] as const)("a talk over before it opened (%s) has the chats listed again", async (reason) => {
  const api = await openChat(SETTLED, withTalk({ talk_start: vi.fn(async (): Promise<TalkReply> => ({ ok: false, reason })) }));
  const before = vi.mocked(api.list_chats).mock.calls.length;
  await userEvent.click(talkButton());
  await waitFor(() => expect(api.list_chats).toHaveBeenCalledTimes(before + 1));
  expect(region()).not.toHaveTextContent("Talk ended");
});

it("with no voice on the PC, Talk offers the download and turns nothing on", async () => {
  const talk_start = vi.fn(async (): Promise<TalkReply> => ({ ok: false, reason: "no_voice" }));
  const api = await openChat(SETTLED, withTalk({ talk_start }));
  await userEvent.type(field(), "Kept");
  await userEvent.click(talkButton());
  const download = await screen.findByRole("button", { name: "Download voices (103 MB)" }); // the row is drawn anew with it
  expect(screen.getByText("Evra needs its voice first.", { selector: "p:not([role])" })).toBeInTheDocument();
  expect(region()).toHaveTextContent("Evra needs its voice first.");
  noStrip();
  expect(screen.queryByRole("button", { name: "Send" })).toBeNull();
  await userEvent.click(download);
  expect(api.download_voices).toHaveBeenCalledTimes(1);
  act(() => emit("voice.state", { ...VOICES_MISSING, download: { state: "running", done: 1, total: 10, reason: "" } }));
  expect(screen.getByRole("button", { name: "Stop" })).toBeInTheDocument();
  act(() => emit("voice.state", VOICES));
  expect(talkButton()).toHaveFocus(); // the box is back, and the owner presses Talk again
  expect(field()).toHaveValue("Kept");
  expect(talk_start).toHaveBeenCalledTimes(1);
});

it("the download can wait", async () => {
  await openChat(SETTLED, withTalk({ talk_start: vi.fn(async (): Promise<TalkReply> => ({ ok: false, reason: "no_voice" })) }));
  await userEvent.click(talkButton());
  await userEvent.click(await screen.findByRole("button", { name: "Not now" }));
  expect(field()).toHaveFocus();
});

it("Talk is not there without an AI model", async () => {
  await openAssistant(withTalk({ get_settings: vi.fn(async () => ({ ...SETTINGS, setup_profile: "later" as const })) }));
  expect(screen.queryByRole("button", { name: "Talk" })).toBeNull();
});

it("a new chat's talk moves the page to it, and the words typed before stay", async () => {
  const made: OpenChat = { chat: { ...CHAT, id: "c9", title: "New chat" }, messages: [], meter: null };
  const api = await openAssistant(withTalk({ open_chat: vi.fn(async () => made) }));
  await userEvent.type(field(), "Half a thought");
  await userEvent.click(screen.getByRole("checkbox", { name: "Don't save this chat" }));
  await userEvent.click(talkButton());
  expect(api.talk_start).toHaveBeenCalledWith(null, false, null);
  await tell({ state: "opening", chat_id: "", mic: "" });
  expect(typeInstead()).toHaveValue("Half a thought");
  const shown = strip();
  await tell({ chat_id: "c9" });
  await waitFor(() => expect(api.open_chat).toHaveBeenCalledWith("c9"));
  expect(strip()).toBe(shown); // the same strip: nothing jumps
  await act(async () =>
    emit("talk.turn", {
      chat_id: "c9",
      question: chatMessage({ id: "q9", chat_id: "c9", role: "user", state: "sent", text: "I should wait.", spoken: true }),
      answer: chatMessage({ id: "a9", chat_id: "c9", spoken: true, seq: 1, said: 0 }),
    }),
  );
  expect(exchange("I should wait.")).toBeInTheDocument();
  expect(typeInstead()).toHaveValue("Half a thought");
  expect(typeInstead()).toHaveFocus();
  await tell({ chat_id: "c9", state: "ended", ended: "owner" });
  expect(field()).toHaveValue("Half a thought");
});

it("a typed turn is sent, and shows at once until its turn comes", async () => {
  const api = await talking();
  await userEvent.type(typeInstead(), "  What now?{Enter}");
  expect(api.talk_say).toHaveBeenCalledWith("What now?");
  expect(typeInstead()).toHaveValue("");
  expect(exchange("What now?")).toBeInTheDocument();
  await act(async () =>
    emit("talk.turn", {
      chat_id: "c1",
      question: chatMessage({ id: "q2", role: "user", state: "sent", text: "What now?" }),
      answer: chatMessage({ id: "a2", spoken: true, seq: 1, said: 0 }),
    }),
  );
  expect(screen.getAllByRole("region", { name: "What now?" })).toHaveLength(1);
});

it("a typed turn that isn't taken goes back to the field, and says so", async () => {
  await talking({ talk_say: vi.fn(async () => ({ ok: false, reason: "unknown" as const })) });
  await userEvent.type(typeInstead(), "What now?{Enter}");
  expect(await within(strip()).findByText("That wasn't sent. Press Enter to try again.")).toBeInTheDocument();
  expect(typeInstead()).toHaveValue("What now?");
  expect(screen.queryByRole("region", { name: "What now?" })).toBeNull();
  await userEvent.type(typeInstead(), "!");
  expect(strip()).not.toHaveTextContent("That wasn't sent");
});

it("while a talk runs, nothing else asks", async () => {
  await talking();
  for (const name of ["Regenerate", "Shorter", "More detail", "Send"]) expect(screen.queryByRole("button", { name })).toBeNull();
  expect(screen.getByRole("button", { name: "Copy" })).toBeInTheDocument();
  await tell({ state: "ended", ended: "owner" });
  expect(screen.getByRole("button", { name: "Regenerate" })).toBeEnabled();
});

it("a new chat's talk shows no starters", async () => {
  await openAssistant(withTalk());
  await screen.findByRole("button", { name: "What's overdue?" });
  await userEvent.click(talkButton());
  await tell({ state: "opening", chat_id: "", mic: "" });
  expect(screen.queryByRole("button", { name: "What's overdue?" })).toBeNull();
});

const OTHER = { ...CHAT, id: "c2", title: "Launch plan" };
const two = { list_chats: vi.fn(async () => [CHAT, OTHER]), open_chat: vi.fn(async (id: string) => (id === "c2" ? { ...SETTLED, chat: OTHER, messages: [] } : SETTLED)) };
const LEAVING: [string, () => Promise<void>][] = [
  ["another chat", async () => userEvent.click(await chatRow("Launch plan"))],
  ["a new chat", async () => userEvent.click(within(head()).getByRole("button", { name: "New chat" }))],
  ["deleting the chat", async () => userEvent.click(within(head()).getByRole("button", { name: "Delete chat" }))],
  ["another page", async () => userEvent.click(screen.getByRole("button", { name: /^Documents/ }))],
  ["a meeting", async () => userEvent.click(screen.getByRole("button", { name: /^Weekly 1:1/ }))],
  ["Settings, by its chord", async () => void (await userEvent.keyboard("{Control>},{/Control}"))],
];

it.each(LEAVING)("%s ends the talk", async (_what, leave) => {
  const api = await talking(two);
  await leave();
  await waitFor(() => expect(api.talk_end).toHaveBeenCalledTimes(1));
  noStrip();
  await tell({ state: "ended", ended: "owner" });
  noStrip();
});

it("a talk that was left says so, in any chat, until its microphone is off", async () => {
  const line = () => screen.queryByText("Turning the microphone off", { selector: "p:not([role])" });
  await talking(two);
  await userEvent.click(await chatRow("Launch plan"));
  await screen.findByRole("heading", { level: 1, name: "Launch plan" });
  expect(line()).toBeInTheDocument();
  expect(region()).toHaveTextContent("Turning the microphone off");
  await tell({ state: "ended", ended: "owner" });
  expect(line()).toBeNull();
});

it("Talk pressed while the last one closes says Starting, and a second press gives it up", async () => {
  const api = await talking(two);
  await userEvent.click(await chatRow("Launch plan"));
  await screen.findByRole("heading", { level: 1, name: "Launch plan" });
  vi.mocked(api.talk_start).mockClear();
  await userEvent.click(talkButton());
  const starting = screen.getByRole("button", { name: "Starting…" });
  expect(starting).not.toHaveAttribute("aria-disabled");
  fireEvent.keyDown(starting, { key: "Enter", repeat: true });
  await userEvent.click(starting);
  expect(talkButton()).toBeInTheDocument();
  await userEvent.click(talkButton());
  await tell({ state: "ended", ended: "owner" });
  await waitFor(() => expect(api.talk_start).toHaveBeenCalledWith("c2", true, null));
  expect(api.talk_start).toHaveBeenCalledTimes(1);
});

/** The strip of a talk that is not in the chat that is open. */
const elsewhere = () => screen.getByRole("region", { name: `Still talking in "${CHAT.title}"` });

/** A talk in c1, left by `leave`, that Python will not end. */
async function stillTalking(leave: () => Promise<void>) {
  const api = await talking({ ...two, talk_end: vi.fn(async () => ({ ok: false })) });
  await leave();
  await waitFor(() => expect(elsewhere()).toHaveTextContent(`Still talking in "${CHAT.title}"`));
  return api;
}

it("a left talk that still runs shows over the chat that is open, and the page stays", async () => {
  const api = await stillTalking(LEAVING[0][1]);
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Launch plan");
  expect(elsewhere()).toHaveTextContent("Listening");
  expect(elsewhere()).toHaveTextContent("Microphone on: Headset (Jabra)");
  expect(elsewhere()).toHaveAttribute("data-state", "listening");
  expect(within(elsewhere()).queryByRole("textbox")).toBeNull();
  expect(region()).toHaveTextContent(`Still talking in "${CHAT.title}". Listening`);
  expect(talkButton()).toHaveAttribute("aria-disabled", "true"); // one talk at a time

  await userEvent.type(field(), "Half a thought");
  await tell({ state: "thinking" });
  expect(elsewhere()).toHaveTextContent("Thinking");
  expect(field()).toHaveValue("Half a thought");
  expect(field()).toHaveFocus();
  expect(vi.mocked(api.open_chat).mock.lastCall).toEqual(["c2"]);

  vi.mocked(api.talk_end).mockClear().mockResolvedValue({ ok: true });
  await userEvent.click(within(elsewhere()).getByRole("button", { name: "End talk" }));
  expect(api.talk_end).toHaveBeenCalledTimes(1);
  expect(elsewhere()).toHaveTextContent("Turning the microphone off");
  await tell({ state: "ended", ended: "owner" });
  noStrip();
  expect(field()).toHaveValue("Half a thought");
});

it("its own chat, opened again, has the whole strip back", async () => {
  const api = await stillTalking(LEAVING[1][1]);
  expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("New chat");
  vi.mocked(api.talk_end).mockClear();
  await userEvent.click(await chatRow(CHAT.title));
  await waitFor(() => expect(typeInstead()).toBeInTheDocument());
  expect(strip()).not.toHaveTextContent("Still talking");
  expect(api.talk_end).not.toHaveBeenCalled();
});

it.each(LEAVING.slice(3))("a talk left for %s that still runs shows there, and the page stays", async (_what, leave) => {
  const api = await stillTalking(leave);
  expect(document.querySelector(".assistant")).toBeNull();
  expect(document.querySelector("[data-talk-says]")).toHaveTextContent(`Still talking in "${CHAT.title}". Listening`);
  vi.mocked(api.talk_end).mockClear();
  await userEvent.click(within(elsewhere()).getByRole("button", { name: "End talk" }));
  expect(api.talk_end).toHaveBeenCalledTimes(1);
});

it("a talk found late never takes the page from the owner", async () => {
  const api = await openChat({ ...SETTLED, chat: OTHER, messages: [] }, withTalk({ list_chats: two.list_chats }));
  vi.mocked(api.open_chat).mockClear();
  await tell({}); // in c1, and never asked for here
  expect(elsewhere()).toHaveTextContent(`Still talking in "${CHAT.title}"`);
  expect(api.open_chat).not.toHaveBeenCalled();
});

it("a talk elsewhere that ends takes the focus to the box, or to the page's title", async () => {
  const api = await stillTalking(LEAVING[0][1]);
  vi.mocked(api.talk_end).mockResolvedValue({ ok: true });
  await userEvent.click(within(elsewhere()).getByRole("button", { name: "End talk" }));
  await tell({ state: "ended", ended: "owner" });
  expect(field()).toHaveFocus();

  await userEvent.click(screen.getByRole("button", { name: /^Documents/ }));
  const says = () => document.querySelector("[data-talk-says]");
  expect(says()).toBeEmptyDOMElement(); // there before its first words
  const region = says();
  await tell({});
  expect(says()).toBe(region);
  expect(region).toHaveTextContent("Listening");
  await userEvent.click(within(elsewhere()).getByRole("button", { name: "End talk" }));
  await tell({ state: "ended", ended: "owner" });
  expect(screen.getByRole("heading", { level: 1 })).toHaveFocus();

  await tell({});
  const add = screen.getByRole("button", { name: /^Add files/ });
  act(() => add.focus());
  await tell({ state: "ended", ended: "owner" });
  expect(add).toHaveFocus(); // the owner was somewhere else
  await tell({});
  act(() => add.blur());
  await tell({ state: "ended", ended: "owner" });
  expect(document.body).toHaveFocus(); // or nowhere
});

it("nor from a new chat, or another page", async () => {
  const api = await openAssistant(withTalk({ list_chats: two.list_chats }));
  await tell({});
  expect(elsewhere()).toBeInTheDocument();
  await tell({ state: "ended", ended: "owner" });
  await userEvent.click(screen.getByRole("button", { name: /^Documents/ }));
  await tell({});
  expect(elsewhere()).toBeInTheDocument();
  expect(document.querySelector(".assistant")).toBeNull();
  expect(api.open_chat).not.toHaveBeenCalled();
});

it("the talk's own chat, and minimising the window, leave it be", async () => {
  const api = await talking(two);
  await userEvent.click(await chatRow(CHAT.title));
  const visible = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
  await act(async () => void document.dispatchEvent(new Event("visibilitychange")));
  visible.mockRestore();
  expect(api.talk_end).not.toHaveBeenCalled();
  expect(strip()).toBeInTheDocument();
});

it("Record is left to end the talk itself", async () => {
  let started: (reply: { ok: boolean }) => void = () => {};
  const start_recording = vi.fn(() => new Promise<{ ok: boolean }>((resolve) => (started = resolve)));
  const api = await talking({ start_recording });
  await userEvent.click(screen.getByRole("button", { name: /^Record/ }));
  expect(start_recording).toHaveBeenCalled();
  expect(api.talk_end).not.toHaveBeenCalled();
  noStrip();
  await tell({ state: "ended", ended: "recording" });
  await act(async () => started({ ok: true }));
  expect(api.talk_end).not.toHaveBeenCalled();
});

it("a window that opens while a talk runs shows it, in its chat", async () => {
  python.state = talkState({ state: "speaking" });
  const api = makeFakeApi(withTalk({ list_chats: vi.fn(async () => [CHAT]), open_chat: vi.fn(async () => SETTLED) }));
  setApiForTests(api);
  render(<App />);
  expect(await screen.findByRole("region", { name: "Talk" })).toHaveTextContent("Speaking");
  expect(await screen.findByRole("heading", { level: 1, name: CHAT.title })).toBeInTheDocument();
  expect(api.talk_start).not.toHaveBeenCalled();
  expect(api.talk_end).not.toHaveBeenCalled();
});

it("the chat is read again when the talk ends and when the window comes back", async () => {
  const api = await talking();
  const missed: OpenChat = { ...SETTLED, messages: [...SETTLED.messages, chatMessage({ id: "q2", role: "user", state: "sent", text: "Never told" })] };
  vi.mocked(api.open_chat).mockResolvedValue(missed);
  await act(async () => void document.dispatchEvent(new Event("visibilitychange")));
  expect(await screen.findByRole("region", { name: "Never told" })).toBeInTheDocument();
  vi.mocked(api.open_chat).mockResolvedValue({
    ...missed,
    messages: [...missed.messages, chatMessage({ id: "q3", role: "user", state: "sent", text: "Nor this" })],
  });
  await tell({ state: "ended", ended: "silence" });
  expect(await screen.findByRole("region", { name: "Nor this" })).toBeInTheDocument();
});

it("the second half of a double click presses nothing", async () => {
  const api = await openChat(SETTLED, withTalk());
  fireEvent.click(talkButton(), { detail: 2 });
  expect(api.talk_start).not.toHaveBeenCalled();
  await userEvent.click(talkButton());
  await tell({});
  fireEvent.click(button("End talk"), { detail: 2 });
  expect(api.talk_end).not.toHaveBeenCalled();
});

it("a held Enter sends nothing", async () => {
  const api = await talking();
  await userEvent.type(typeInstead(), "Hello");
  const held = createEvent.keyDown(typeInstead(), { key: "Enter", repeat: true });
  fireEvent(typeInstead(), held);
  expect(held.defaultPrevented).toBe(true);
  expect(api.talk_say).not.toHaveBeenCalled();
});

it("a failed turn is read out once", async () => {
  await talking();
  await act(async () =>
    emit("talk.turn", {
      chat_id: "c1",
      question: chatMessage({ id: "q2", role: "user", state: "sent", text: "And?", spoken: true }),
      answer: chatMessage({ id: "a2", spoken: true, seq: 1, said: 0 }),
    }),
  );
  expect(region()).toHaveTextContent(/^Listening$/);
  updated(chatMessage({ id: "a2", state: "failed", reason: "timeout", spoken: true }));
  expect(region()).toHaveTextContent(/^The model took too long to answer\.$/);
  await tell({ state: "thinking" });
  expect(region()).toHaveTextContent(/^Thinking$/); // said once
  await tell({ state: "listening" });
  expect(region()).toHaveTextContent(/^Listening$/);
});
