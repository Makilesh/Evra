import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  setApiForTests,
  type ChatMessage,
  type ChatSummary,
  type CitedPassage,
  type EvraApi,
  type ItemStatus,
  type OpenChat,
  type OllamaStartReply,
  type OpenPromise,
  type RecordRow,
} from "@/bridge";
import { strings } from "@/strings";
import { dayLabel } from "@/format";
import { CHAT, MEETING, SETTINGS, TODAY, chatMessage } from "@/test/fakeApi";
import { QUESTION, exchange, openChat, updated } from "@/test/assistantPage";

// the page reads each date's year against the clock: pinned, it reads the same in any year
beforeEach(() => vi.setSystemTime(TODAY));
afterEach(() => {
  vi.useRealTimers();
  setApiForTests(null);
});

const PRIYA = { id: "p1", name: "Priya" };
const DAY = dayLabel(MEETING.started_at, TODAY.getTime());

/** A My meetings question, as Python's view gives it. */
const asked = (id: string, text: string) => chatMessage({ id, role: "user", mode: "meetings", state: "sent", text });
/** A My meetings answer, stored. */
const answered = (fields: Partial<ChatMessage> & { id: string }) =>
  chatMessage({ mode: "meetings", kind: "topic", state: "answered", ...fields });
/** A My meetings chat with these messages. */
const meetingsChat = (...messages: ChatMessage[]): OpenChat => ({ chat: { ...CHAT, mode: "meetings" }, messages, meter: null });
const NOTES = { searched: 9, read: 3, from: "2026-11-01", to: "2026-11-30", source: "notes" as const };

const SEND: OpenPromise = {
  id: "i1",
  text: "Send the proposal",
  due: "by Thursday",
  owner: "You",
  meeting_id: "m1",
  meeting_title: "Weekly 1:1",
  started_at: MEETING.started_at,
  person: PRIYA,
  utterance_id: "u2",
  start_ms: 110_000,
};
const DECK: OpenPromise = { ...SEND, id: "i3", text: "Share the deck", due: null, utterance_id: null, start_ms: null };
const MARKETING: OpenPromise = { ...SEND, id: "i2", text: "Tell marketing about October 14", due: "today", owner: "Them" };
const OFFSITE: OpenPromise = { ...DECK, id: "i4", text: "Book the offsite" }; // open, but not in the answer

/** Python's promises: what is still open, and the statuses saved. */
function promisesApi(): Partial<EvraApi> {
  const saved = new Map<string, ItemStatus>();
  const open = (p: OpenPromise) => (saved.get(p.id) ?? "open") === "open";
  return {
    list_promises: vi.fn(async () => ({ you: [SEND, DECK, OFFSITE].filter(open), them: [MARKETING].filter(open), set_aside: [] })),
    set_item_status: vi.fn(async (id: string, status: ItemStatus) => {
      saved.set(id, status);
      return { ok: true };
    }),
  };
}

it("a list answer shows the promise rows and ticks through the queue", async () => {
  const question = asked("q1", "What's still open from this week?");
  const list = answered({
    id: "a1",
    kind: "list",
    // i9 was done since: the window's list no longer has it
    lists: [{ what: "promises", count: 4, meetings: 2, side: "both", overdue: false, from: "2026-11-16", to: "2026-11-22", rows: ["i3", "i1", "i2", "i9"] }],
    chips: [{ chip: "theirs_only" }, { chip: "mine_only" }],
  });
  const api = await openChat(meetingsChat(question, list), promisesApi());
  const answer = exchange(question.text);
  expect(answer).toHaveTextContent("4 open promises from 2 meetings, 16–22 Nov");
  await within(answer).findByRole("checkbox", { name: "Done: Share the deck" });
  // the window's rows, in the answer's order, through the Promises page's sections
  const you = within(answer).getByRole("region", { name: "You promised" });
  expect(within(you).getAllByRole("checkbox").map((box) => box.getAttribute("aria-label"))).toEqual([
    "Done: Share the deck",
    "Done: Send the proposal",
  ]);
  expect(within(answer).getByRole("region", { name: "They promised" })).toHaveTextContent("Tell marketing about October 14");
  expect(answer).not.toHaveTextContent("Book the offsite");
  expect(answer).toHaveTextContent("1 done or set aside since");

  expect(screen.getByRole("button", { name: "Promises 4 open" })).toBeInTheDocument();
  await userEvent.click(within(answer).getByRole("checkbox", { name: "Done: Send the proposal" }));
  expect(api.set_item_status).toHaveBeenCalledWith("i1", "done");
  expect(await screen.findByRole("button", { name: "Promises 3 open" })).toBeInTheDocument(); // the rail moves with it
  expect(within(you).getByRole("button", { name: "Undo" })).toBeInTheDocument();

  await userEvent.click(within(answer).getByRole("button", { name: "Theirs only" }));
  expect(api.choose).toHaveBeenCalledWith("a1", "chip", 0, "Theirs only");
});

it("decisions and meetings in a list open their meetings", async () => {
  const decision: RecordRow = {
    id: "d1",
    kind: "decision",
    text: "Launch moves to October 14.",
    meeting_id: "m1",
    meeting_title: "Weekly 1:1",
    started_at: MEETING.started_at,
    person: PRIYA,
    utterance_id: "u1",
    start_ms: 65_000,
  };
  const question = asked("q1", "What did we decide?");
  const list = answered({
    id: "a1",
    kind: "list",
    lists: [
      { what: "decisions", count: 1, meetings: 1, side: "both", overdue: false, from: null, to: null, rows: [decision] },
      { what: "meetings", count: 1, meetings: 1, side: "both", overdue: false, from: null, to: null, rows: [MEETING] },
    ],
  });
  await openChat(meetingsChat(question, list));
  const answer = () => exchange(question.text);
  expect(answer()).toHaveTextContent("1 decision from 1 meeting, all dates");
  expect(answer()).toHaveTextContent("1 meeting, all dates");

  await userEvent.click(within(answer()).getByRole("button", { name: "Jump to 01:05 in the transcript" }));
  expect(await screen.findByRole("tab", { name: "Transcript", selected: true })).toHaveFocus();
  expect(screen.getByText("Marketing wants October 14.").closest("li")).toHaveAttribute("data-highlighted", "true");

  await userEvent.click(screen.getByRole("button", { name: "Assistant" }));
  await userEvent.click(within(answer()).getByRole("button", { name: `Priya · Weekly 1:1 · ${DAY}` }));
  expect(await screen.findByRole("tab", { name: "Note", selected: true })).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "Assistant" }));
  await userEvent.click(within(answer()).getByRole("button", { name: (name) => name.startsWith("Weekly 1:1") }));
  expect(await screen.findByRole("tab", { name: "Note", selected: true })).toBeInTheDocument();
});

it("grounded points open their meetings, a detail at its line", async () => {
  const meetings = [{ id: "m1", title: "Weekly 1:1", started_at: MEETING.started_at }];
  const topicQuestion = asked("q1", "What about the launch?");
  const topic = answered({ id: "a1", coverage: NOTES, points: [{ text: "Launch moves to October 14.", meetings, lines: [] }] });
  const detailQuestion = asked("q2", "What exactly did they say?");
  const line = { utterance_id: "u1", meeting_id: "m1", start_ms: 65_000, speaker: "Priya", text: "Marketing wants October 14." };
  const detail = answered({
    id: "a2",
    kind: "detail",
    coverage: { ...NOTES, read: 1, source: "lines" },
    points: [{ text: "Marketing asked for the 14th.", meetings, lines: [line] }],
  });
  await openChat(meetingsChat(topicQuestion, topic, detailQuestion, detail));
  expect(exchange(topicQuestion.text)).toHaveTextContent("Searched 9 meetings · 1–30 Nov · read 3 notes");
  expect(exchange(detailQuestion.text)).toHaveTextContent("Searched 9 meetings · 1–30 Nov · read lines from 1 meeting");
  expect(exchange(detailQuestion.text)).toHaveTextContent("PriyaMarketing wants October 14.");

  await userEvent.click(within(exchange(topicQuestion.text)).getByRole("button", { name: `Weekly 1:1 · ${DAY}` }));
  expect(await screen.findByRole("tab", { name: "Note", selected: true })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Assistant" }));
  await userEvent.click(within(exchange(detailQuestion.text)).getByRole("button", { name: "Jump to 01:05 in the transcript" }));
  expect(await screen.findByRole("tab", { name: "Transcript", selected: true })).toBeInTheDocument();
  expect(screen.getByText("Marketing wants October 14.").closest("li")).toHaveAttribute("data-highlighted", "true");
});

it("Regenerate offers Shorter and More detail on the last General answer only", async () => {
  const first = chatMessage({ id: "a1", kind: "answer", state: "answered", text: "A first answer." });
  const again = chatMessage({ id: "q2", role: "user", state: "sent", text: "And in one line?" });
  const second = chatMessage({ id: "a2", kind: "answer", state: "answered", text: "A second answer." });
  const regenerate = vi.fn(async () => ({ ok: true, chat: CHAT, question: again, answer: { ...second, state: "asking" as const, text: "" } }));
  await openChat({ chat: CHAT, messages: [QUESTION, first, again, second], meter: null }, { regenerate });
  const older = exchange(QUESTION.text);
  const last = exchange(again.text);
  expect(within(older).getByRole("button", { name: "Copy" })).toBeInTheDocument();
  expect(within(last).getByRole("button", { name: "Copy" })).toBeInTheDocument();
  for (const name of ["Regenerate", "Shorter", "More detail"]) {
    expect(within(older).queryByRole("button", { name })).toBeNull();
    expect(within(last).getByRole("button", { name })).toBeEnabled();
  }

  const steers = [
    ["Shorter", "shorter"],
    ["More detail", "longer"],
    ["Regenerate", "again"],
  ] as const;
  for (const [name, steer] of steers) {
    await userEvent.click(within(last).getByRole("button", { name }));
    expect(regenerate).toHaveBeenLastCalledWith("a2", steer);
    expect(within(last).queryByText("A second answer.")).toBeNull(); // written anew in its place
    expect(screen.getByRole("button", { name: "Stop" })).toBeInTheDocument();
    updated({ ...second, text: `Written ${steer}.` });
    expect(within(last).getByText(`Written ${steer}.`)).toBeInTheDocument();
  }
});

it("not found offers Ask in General", async () => {
  const question = asked("q1", "What did we decide about the office move?");
  const nothing = answered({
    id: "a1",
    state: "not_found",
    coverage: { searched: 8, read: 0, from: null, to: null, source: "notes" },
    offer: "general",
    stages: [{ stage: "planning", count: null }],
  });
  const list_chats = vi.fn(async (): Promise<ChatSummary[]> => [{ ...CHAT, mode: "meetings" }]);
  const api = await openChat(meetingsChat(question, nothing), { list_chats });
  const answer = exchange(question.text);
  expect(answer).toHaveTextContent("Searched 8 meetings, all dates: nothing on this.");
  expect(within(answer).getByRole("button", { name: "Steps" })).toHaveAttribute("aria-expanded", "false");
  expect(screen.getByRole("radio", { name: "My meetings" })).toHaveAttribute("aria-checked", "true");

  // the switch moves at once, even when the question has to wait
  vi.mocked(api.ask_assistant).mockResolvedValueOnce({ ok: false, reason: "busy", busy_chat: { id: "c2", title: "Launch plan" } });
  await userEvent.click(within(answer).getByRole("button", { name: "Ask in General" }));
  expect(await screen.findByText('Wait for the answer in "Launch plan", or stop it.')).toBeInTheDocument();
  expect(screen.getByRole("radio", { name: "General" })).toHaveAttribute("aria-checked", "true");

  list_chats.mockResolvedValue([{ ...CHAT, mode: "general" }]); // Python's chat follows the question's mode
  await userEvent.click(within(answer).getByRole("button", { name: "Ask in General" }));
  expect(api.ask_assistant).toHaveBeenLastCalledWith("c1", "general", question.text, true, null, null);
  expect(screen.getByRole("radio", { name: "General" })).toHaveAttribute("aria-checked", "true");
});

it("says what Evra won't answer, and what isn't in the meetings", async () => {
  const mood = asked("q1", "Did Sam seem annoyed?");
  const review = asked("q2", "Is Sam doing badly?");
  const weather = asked("q3", "What's the capital of Peru?");
  await openChat(
    meetingsChat(
      mood,
      answered({ id: "a1", kind: "decline", reason: "mood" }),
      review,
      answered({ id: "a2", kind: "decline", reason: "performance" }),
      weather,
      answered({ id: "a3", kind: "general", offer: "general" }),
    ),
  );
  expect(exchange(mood.text)).toHaveTextContent("Evra doesn't guess how people felt. Ask what was said, and you'll get their words.");
  expect(exchange(review.text)).toHaveTextContent("Evra doesn't build a case about a person from meetings.");
  expect(exchange(weather.text)).toHaveTextContent("This isn't in your meetings.");
  expect(within(exchange(weather.text)).getByRole("button", { name: "Ask in General" })).toBeInTheDocument();
  expect(within(exchange(mood.text)).queryByRole("button", { name: "Ask in General" })).toBeNull();
});

it("ask back sends the chosen person", async () => {
  const question = asked("q1", "What did she promise?");
  const who = answered({
    id: "a1",
    kind: "ask_back",
    ask: "who",
    choices: [
      { kind: "person", person_id: "p1", name: "Priya" },
      { kind: "person", person_id: "p2", name: "Sam" },
    ],
  });
  const choose = vi.fn(async () => ({
    ok: true,
    chat: { ...CHAT, mode: "meetings" as const, replying: true },
    question: asked("q2", "Sam"),
    answer: chatMessage({ id: "a2", mode: "meetings" }),
  }));
  await openChat(meetingsChat(question, who), { choose });
  const answer = exchange(question.text);
  expect(answer).toHaveTextContent("Who do you mean?");
  await userEvent.click(within(answer).getByRole("button", { name: "Sam" }));
  expect(choose).toHaveBeenCalledWith("a1", "choice", 1, "Sam");
  expect(await screen.findByRole("region", { name: "Sam" })).toBeInTheDocument(); // asked as a new question
  expect(within(answer).getByRole("button", { name: "Priya" })).toBeDisabled(); // while its answer is written
});

it("asks back for dates or a meeting, or says to type the answer", async () => {
  const when = asked("q1", "What did we decide?");
  const which = asked("q2", "What did she say then?");
  const none = asked("q3", "What did he promise?");
  const api = await openChat(
    meetingsChat(
      when,
      answered({
        id: "a1",
        kind: "ask_back",
        ask: "when",
        choices: [
          { kind: "dates", when: "this_week" },
          { kind: "dates", when: "last_week" },
          { kind: "dates", when: "this_month" },
        ],
      }),
      which,
      answered({ id: "a2", kind: "ask_back", ask: "which_meeting", choices: [{ kind: "meeting", meeting_id: "m1", title: "Weekly 1:1", started_at: MEETING.started_at }] }),
      none,
      answered({ id: "a3", kind: "ask_back", ask: "who", choices: [] }),
    ),
  );
  expect(exchange(when.text)).toHaveTextContent("Which dates?");
  for (const name of ["This week", "Last week", "This month"]) {
    expect(within(exchange(when.text)).getByRole("button", { name })).toBeInTheDocument();
  }
  expect(exchange(which.text)).toHaveTextContent("Which meeting?");
  await userEvent.click(within(exchange(which.text)).getByRole("button", { name: (name) => name.startsWith("Weekly 1:1") }));
  expect(api.choose).toHaveBeenCalledWith("a2", "choice", 0, "Weekly 1:1");
  expect(exchange(none.text)).toHaveTextContent("Who do you mean?Type the answer in the box below.");
});

it("a removed answer says so", async () => {
  const question = asked("q1", "What did Sam say about the error codes?");
  await openChat(meetingsChat(question, answered({ id: "a1", state: "removed" })));
  expect(exchange(question.text)).toHaveTextContent("An answer that used a deleted meeting was removed");
});

it("the CPU notice and the points removed show", async () => {
  const hiring = asked("q1", "What did we say about hiring?");
  const reading = chatMessage({ id: "a1", mode: "meetings", state: "asking", stage: "reading", stages: [{ stage: "planning", count: null }, { stage: "reading", count: 3 }], cpu: true, seq: 2 });
  const exact = asked("q2", "What exactly did they say?");
  const exactly = answered({ id: "a2", kind: "detail", coverage: { ...NOTES, source: "lines" }, dropped: 1, points: [{ text: "Two roles open.", meetings: [], lines: [] }] });
  const held = asked("q3", "And the budget?");
  const unchecked = answered({ id: "a3", state: "unchecked", coverage: NOTES, dropped: 4 });
  await openChat({ ...meetingsChat(exact, exactly, held, unchecked, hiring, reading), chat: { ...CHAT, mode: "meetings", replying: true } });
  expect(screen.getByText("The model is partly on the CPU, so answers will be slow.")).toBeInTheDocument();
  expect(exchange(hiring.text)).toHaveTextContent("Reading 3 notes");
  expect(exchange(exact.text)).toHaveTextContent("1 point removed: not in what was said");
  expect(exchange(held.text)).toHaveTextContent("4 points removed: not in the notes"); // none held

  updated(answered({ id: "a1", coverage: NOTES, dropped: 2, cpu: true, points: [{ text: "Two backend roles.", meetings: [], lines: [] }] }));
  expect(screen.queryByText("The model is partly on the CPU, so answers will be slow.")).toBeNull(); // only while written
  expect(exchange(hiring.text)).toHaveTextContent("2 points removed: not in the notes");
});

it("a failed answer says what to do, and asks again where that can help", async () => {
  const down = asked("q1", "Catch me up on Sam");
  const missing = asked("q2", "And Priya?");
  const long = asked("q3", "Everything about everyone");
  const api = await openChat(
    meetingsChat(
      down,
      answered({ id: "a1", state: "failed", reason: "ollama_down", stages: [{ stage: "planning", count: null }] }),
      missing,
      answered({ id: "a2", state: "failed", reason: "model_missing" }),
      long,
      answered({ id: "a3", state: "failed", reason: "too_long" }),
    ),
  );
  const first = exchange(down.text);
  expect(first).toHaveTextContent("Not answered");
  expect(first).toHaveTextContent("Ollama isn't running. Start it from the system tray (or install it from ollama.com).");
  expect(first).not.toHaveTextContent("Searched"); // a reply cut short promises no coverage
  expect(within(first).getByRole("button", { name: "Steps" })).toBeInTheDocument();
  expect(exchange(missing.text)).toHaveTextContent(
    "The note model isn't installed in Ollama. Choose another in Settings, or install it with ollama pull.",
  );
  expect(within(exchange(long.text)).queryByRole("button", { name: "Ask again" })).toBeNull();
  await userEvent.click(within(first).getByRole("button", { name: "Ask again" }));
  expect(api.ask_assistant).toHaveBeenCalledWith("c1", "meetings", down.text, true, null, null);
});

it("a General answer that sounds like the meetings offers to ask them", async () => {
  const general = chatMessage({ id: "a1", kind: "answer", state: "answered", text: "Here is an outline.", offer: "meetings" });
  const api = await openChat({ chat: CHAT, messages: [QUESTION, general], meter: null });
  const answer = exchange(QUESTION.text);
  expect(answer).toHaveTextContent("General · not from your meetings or the web");
  await userEvent.click(within(answer).getByRole("button", { name: "Ask My meetings instead" }));
  expect(api.ask_assistant).toHaveBeenCalledWith("c1", "meetings", QUESTION.text, true, null, null);
});

it("a General answer cut at its length limit keeps its text and says it was cut", async () => {
  const cut = chatMessage({ id: "a1", kind: "answer", state: "answered", text: "def f():", reason: "cut_off" });
  await openChat({ chat: CHAT, messages: [QUESTION, cut], meter: null });
  const answer = exchange(QUESTION.text);
  expect(answer).toHaveTextContent("def f():");
  expect(answer).toHaveTextContent("Cut off at the answer's length limit.");
});

it("lists an answer's sources and opens one", async () => {
  const sourced = chatMessage({
    id: "a1",
    kind: "answer",
    state: "answered",
    text: "The okapi is a giraffe relative [1].",
    sources: [
      { n: 1, tool: "wikipedia", title: "Okapi", url: "https://en.wikipedia.org/wiki/Okapi", site: "en.wikipedia.org", date: "" },
      { n: 2, tool: "weather", title: "Weather for Chennai, India", url: "https://open-meteo.com/", site: "open-meteo.com", date: "" },
    ],
  });
  const api = await openChat({ chat: CHAT, messages: [QUESTION, sourced], meter: null });
  const answer = exchange(QUESTION.text);
  expect(within(answer).getByText(strings.sources)).toBeInTheDocument();
  const first = within(answer).getByRole("button", { name: "1. Okapi — en.wikipedia.org" });
  expect(within(answer).getByRole("button", { name: "2. Weather for Chennai, India — open-meteo.com" })).toBeInTheDocument();
  expect(answer).toHaveTextContent("Weather data by Open-Meteo.com");
  await userEvent.click(first);
  expect(api.open_link).toHaveBeenCalledWith("https://en.wikipedia.org/wiki/Okapi");
});

it("shows the searches made for an answer", async () => {
  const searches = [
    { tool: "wikipedia", text: "Arthur Mensch" },
    { tool: "weather", text: "Oslo" },
    { tool: "news", text: "headlines" },
  ];
  const looked = chatMessage({ id: "a1", kind: "answer", state: "answered", text: "He is 34.", searches });
  await openChat({ chat: CHAT, messages: [QUESTION, looked], meter: null });
  expect(exchange(QUESTION.text)).toHaveTextContent("Searched for: Arthur Mensch · weather in Oslo · news headlines");
});

it("has no searches line for an answer made without one", async () => {
  await openChat({ chat: CHAT, messages: [QUESTION, chatMessage({ id: "a1", kind: "answer", state: "answered", text: "Hi." })], meter: null });
  expect(exchange(QUESTION.text)).not.toHaveTextContent("Searched for");
});

it("a General answer with sources is labelled as from the web, one without as not", async () => {
  const web = chatMessage({
    id: "a1",
    kind: "answer",
    state: "answered",
    text: "Yes [1].",
    sources: [{ n: 1, tool: "wikipedia", title: "Okapi", url: "https://en.wikipedia.org/wiki/Okapi", site: "en.wikipedia.org", date: "" }],
  });
  await openChat({ chat: CHAT, messages: [QUESTION, web], meter: null });
  expect(exchange(QUESTION.text)).toHaveTextContent(strings.generalWebLabel);
  expect(exchange(QUESTION.text)).not.toHaveTextContent(strings.generalLabel);
});

it("a General answer with no sources keeps the not-from-the-web label", async () => {
  const plain = chatMessage({ id: "a1", kind: "answer", state: "answered", text: "Yes." });
  await openChat({ chat: CHAT, messages: [QUESTION, plain], meter: null });
  expect(exchange(QUESTION.text)).toHaveTextContent(strings.generalLabel);
  expect(exchange(QUESTION.text)).not.toHaveTextContent(strings.generalWebLabel);
});

it("a live General answer that looked things up is labelled as from the web", async () => {
  const live = chatMessage({
    id: "a1",
    state: "streaming",
    stage: "writing",
    stages: [{ stage: "searching", count: 2 }, { stage: "writing", count: null }],
    text: "Partly",
    seq: 2,
  });
  await openChat({ chat: { ...CHAT, replying: true }, messages: [QUESTION, live], meter: null });
  expect(exchange(QUESTION.text)).toHaveTextContent(strings.generalWebLabel);
});

it("a source whose link the bridge fails to open raises nothing", async () => {
  const sourced = chatMessage({
    id: "a1",
    kind: "answer",
    state: "answered",
    text: "Yes [1].",
    sources: [{ n: 1, tool: "wikipedia", title: "Okapi", url: "https://en.wikipedia.org/wiki/Okapi", site: "en.wikipedia.org", date: "" }],
  });
  const unhandled = vi.fn();
  process.on("unhandledRejection", unhandled);
  const api = await openChat({ chat: CHAT, messages: [QUESTION, sourced], meter: null }, { open_link: vi.fn(async () => Promise.reject(new Error("bridge"))) });
  await userEvent.click(within(exchange(QUESTION.text)).getByRole("button", { name: "1. Okapi — en.wikipedia.org" }));
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(api.open_link).toHaveBeenCalledTimes(1);
  expect(unhandled).not.toHaveBeenCalled();
  process.off("unhandledRejection", unhandled);
});

it("a source with a date shows it after the site", async () => {
  const news = chatMessage({
    id: "a1",
    kind: "answer",
    state: "answered",
    text: "Rates moved [1].",
    sources: [{ n: 1, tool: "rates", title: "Euro rates", url: "https://frankfurter.dev/", site: "frankfurter.dev", date: "2026-12-08" }],
  });
  await openChat({ chat: CHAT, messages: [QUESTION, news], meter: null });
  expect(within(exchange(QUESTION.text)).getByRole("button", { name: "1. Euro rates — frankfurter.dev, 2026-12-08" })).toBeInTheDocument();
  expect(exchange(QUESTION.text)).not.toHaveTextContent("Open-Meteo");
});

it("says when the web could not be reached", async () => {
  const offline = chatMessage({ id: "a1", kind: "answer", state: "answered", text: "From memory.", reason: "web_failed" });
  await openChat({ chat: CHAT, messages: [QUESTION, offline], meter: null });
  expect(exchange(QUESTION.text)).toHaveTextContent(strings.webFailed);
});

it("says which pasted link could not be read and why", async () => {
  const skipped = chatMessage({
    id: "a1",
    kind: "answer",
    state: "answered",
    text: "From memory.",
    skipped: [
      { site: "example.com", why: "not_text" },
      { site: "intra.example", why: "weird" },
      { site: "", why: "blocked" },
    ],
  });
  await openChat({ chat: CHAT, messages: [QUESTION, skipped], meter: null });
  expect(exchange(QUESTION.text)).toHaveTextContent("Couldn't read example.com: it isn't a web page or plain text");
  expect(exchange(QUESTION.text)).toHaveTextContent("Couldn't read intra.example: something went wrong reading it");
  expect(exchange(QUESTION.text)).toHaveTextContent("Couldn't read a link: it points inside this PC or network");
  expect(exchange(QUESTION.text)).not.toHaveTextContent(strings.webFailed);
});

it("shows the lookup step while sources are fetched", async () => {
  const looking = chatMessage({ id: "a1", state: "streaming", stage: "searching", stages: [{ stage: "searching", count: 3 }], seq: 1 });
  await openChat({ chat: { ...CHAT, replying: true }, messages: [QUESTION, looking], meter: null });
  expect(exchange(QUESTION.text)).toHaveTextContent("Looking up 3 sources");
});

it("a whole General answer says nothing about a limit", async () => {
  const whole = chatMessage({ id: "a1", kind: "answer", state: "answered", text: "Done." });
  await openChat({ chat: CHAT, messages: [QUESTION, whole], meter: null });
  expect(exchange(QUESTION.text)).not.toHaveTextContent("Cut off");
});

it("with no AI model set up, an answer's own buttons wait too: they would only fail", async () => {
  const question = asked("q1", "What did we decide about the office move?");
  const nothing = answered({
    id: "a1",
    state: "not_found",
    coverage: { searched: 8, read: 0, from: null, to: null, source: "notes" },
    offer: "general",
  });
  const list_chats = vi.fn(async (): Promise<ChatSummary[]> => [{ ...CHAT, mode: "meetings" }]);
  const get_settings = async () => ({ ...SETTINGS, setup_profile: "later" });
  await openChat(meetingsChat(question, nothing), { list_chats, get_settings });
  expect(await screen.findByText("The Assistant needs an AI model, and none is set up.")).toBeInTheDocument();
  expect(within(exchange(question.text)).getByRole("button", { name: "Ask in General" })).toBeDisabled();
});

it("a failed answer's action sits under its sentence, not across the rule", async () => {
  const down = asked("q1", "What happened");
  await openChat(meetingsChat(down, answered({ id: "a1", state: "failed", reason: "ollama_down" })));
  const again = within(exchange(down.text)).getByRole("button", { name: "Ask again" });
  expect(again.closest(".sheet-point")).toHaveTextContent("Ollama isn't running.");
});

it("with the owner's Ollama installed, a failure because it isn't running starts it and asks again", async () => {
  const down = asked("q1", "What happened");
  let started: (reply: OllamaStartReply) => void = () => {};
  const api = await openChat(meetingsChat(down, answered({ id: "a1", state: "failed", reason: "ollama_down" })), {
    get_settings: vi.fn(async () => ({ ...SETTINGS, ollama_app: true })),
    start_ollama: vi.fn()
      .mockResolvedValueOnce({ ok: true, result: "running" }) // as the page opens
      .mockImplementationOnce(() => new Promise((resolve) => (started = resolve))),
  });
  const answer = exchange(down.text);
  expect(within(answer).queryByRole("button", { name: "Ask again" })).toBeNull();
  await userEvent.click(within(answer).getByRole("button", { name: "Start Ollama" }));
  expect(within(answer).getByRole("button", { name: "Starting Ollama…" })).toBeDisabled();
  expect(api.ask_assistant).not.toHaveBeenCalled();
  await act(async () => started({ ok: true, result: "started" }));
  expect(api.ask_assistant).toHaveBeenCalledWith("c1", "meetings", down.text, true, null, null);
});

it("an Ollama that doesn't start says so, and asks nothing", async () => {
  const down = asked("q1", "What happened");
  const api = await openChat(meetingsChat(down, answered({ id: "a1", state: "failed", reason: "ollama_down" })), {
    get_settings: vi.fn(async () => ({ ...SETTINGS, ollama_app: true })),
    start_ollama: vi.fn(async (): Promise<OllamaStartReply> => ({ ok: false, result: "no_answer" })),
  });
  const answer = exchange(down.text);
  await userEvent.click(within(answer).getByRole("button", { name: "Start Ollama" }));
  expect(await within(answer).findByText("Ollama didn't start. Start it from the system tray, then try again.")).toBeInTheDocument();
  expect(api.ask_assistant).not.toHaveBeenCalled();
});

const PASSAGE = {
  document_id: "doc1",
  chunk_id: "k1",
  name: "Launch plan.pdf",
  ext: "pdf",
  page: 4,
  heading: "",
  part: 2,
  text: "The launch moves to October 14.",
  removed: false,
};

/** An answer whose one point cites these passages and no meeting. */
async function citing(passages: CitedPassage[], overrides: Partial<EvraApi> = {}) {
  const question = asked("q1", "What does the plan say?");
  const answer = answered({
    id: "a1",
    coverage: { ...NOTES, documents: 1 },
    points: [{ text: "The launch moves.", meetings: [], lines: [], passages }],
  });
  const api = await openChat(meetingsChat(question, answer), overrides);
  return { api, shown: () => exchange(question.text) };
}

it.each([
  ["a PDF's page", { ext: "pdf", page: 4 }, "p. 4"],
  ["a slide", { ext: ".PPTX", page: 7 }, "slide 7"],
  ["a Word file's last heading", { ext: "docx", page: null, heading: "Plan \u203a Dates" }, "Dates"],
  ["a Markdown file's heading", { ext: "md", page: null, heading: "Dates" }, "Dates"],
  ["a Word file without a heading", { ext: "docx", page: null }, "Part 2"],
  ["a PDF without a page", { ext: "pdf", page: null, heading: "Dates" }, "Part 2"],
])("a passage chip names its place: %s", async (_, fields, place) => {
  const { shown } = await citing([{ ...PASSAGE, ...fields }]);
  expect(within(shown()).getByRole("button", { name: `Launch plan.pdf · ${place}` })).toHaveAttribute("aria-expanded", "false");
});

it("a passage chip opens its passage and its file, and closes again", async () => {
  const { api, shown } = await citing([PASSAGE]);
  const chip = within(shown()).getByRole("button", { name: "Launch plan.pdf · p. 4" });
  expect(shown()).not.toHaveTextContent(PASSAGE.text);
  expect(within(shown()).queryByRole("button", { name: "Open file" })).toBeNull();

  await userEvent.click(chip);
  expect(chip).toHaveAttribute("aria-expanded", "true");
  expect(shown()).toHaveTextContent(PASSAGE.text);
  await userEvent.click(within(shown()).getByRole("button", { name: "Open file" }));
  expect(api.open_document).toHaveBeenCalledWith("doc1");
  expect(shown()).not.toHaveTextContent(strings.documentNotOpened);

  await userEvent.click(chip);
  expect(shown()).not.toHaveTextContent(PASSAGE.text);
});

it("says when a passage's file couldn't be opened", async () => {
  const { shown } = await citing([PASSAGE], { open_document: vi.fn(async () => ({ ok: false })) });
  await userEvent.click(within(shown()).getByRole("button", { name: "Launch plan.pdf · p. 4" }));
  await userEvent.click(within(shown()).getByRole("button", { name: "Open file" }));
  expect(await within(shown()).findByText(strings.documentNotOpened)).toBeInTheDocument();
});

it("a removed passage says so and offers no file", async () => {
  const { shown } = await citing([{ ...PASSAGE, text: null, removed: true }]);
  expect(shown()).toHaveTextContent("Removed document");
  expect(shown()).not.toHaveTextContent("Launch plan.pdf");
  expect(within(shown()).queryByRole("button", { name: "Removed document" })).toBeNull();
  expect(within(shown()).queryByRole("button", { name: "Open file" })).toBeNull();
});

it("shows passage chips after a point's meetings", async () => {
  const question = asked("q1", "What about the launch?");
  const meetings = [{ id: "m1", title: "Weekly 1:1", started_at: MEETING.started_at }];
  const answer = answered({ id: "a1", coverage: NOTES, points: [{ text: "Launch moves.", meetings, lines: [], passages: [PASSAGE] }] });
  await openChat(meetingsChat(question, answer));
  const names = within(exchange(question.text))
    .getAllByRole("button")
    .map((button) => button.textContent);
  expect(names.indexOf("Launch plan.pdf · p. 4")).toBe(names.indexOf(`Weekly 1:1 · ${DAY}`) + 1);
});

it.each([
  ["notes alone", NOTES, "Searched 9 meetings · 1–30 Nov · read 3 notes"],
  ["notes and documents", { ...NOTES, documents: 2 }, "Searched 9 meetings and 2 documents · 1–30 Nov · read 3 notes"],
  [
    "lines and a document",
    { ...NOTES, read: 1, source: "lines" as const, documents: 1 },
    "Searched 9 meetings and 1 document · 1–30 Nov · read lines from 1 meeting",
  ],
  ["passages alone", { ...NOTES, read: 0, source: "passages" as const, documents: 2 }, "Searched 2 documents"],
])("the coverage line counts the documents searched: %s", async (_, coverage, line) => {
  const question = asked("q1", "What about the launch?");
  await openChat(meetingsChat(question, answered({ id: "a1", coverage, points: [{ text: "Launch moves.", meetings: [], lines: [] }] })));
  expect(within(exchange(question.text)).getByText(line)).toBeInTheDocument();
});

it("a passages-only answer's steps and removed points speak of documents", async () => {
  const question = asked("q1", "What does the plan say?");
  const coverage = { ...NOTES, read: 0, source: "passages" as const, documents: 2 };
  const stages = [{ stage: "reading" as const, count: 0 }];
  await openChat(meetingsChat(question, answered({ id: "a1", coverage, stages, dropped: 1 })));
  const shown = exchange(question.text);
  await userEvent.click(within(shown).getByRole("button", { name: "Steps" }));
  expect(shown).toHaveTextContent("Reading documents");
  expect(shown).toHaveTextContent("1 point removed: not in the documents");
});

it.each([
  ["meetings and documents", "notes" as const, "Searched 9 meetings and 2 documents, 1–30 Nov: nothing on this."],
  ["passages alone", "passages" as const, "Searched 2 documents: nothing on this."],
])("not found says what was searched: %s", async (_, source, line) => {
  const question = asked("q1", "What about the office move?");
  const coverage = { ...NOTES, read: 0, source, documents: 2 };
  await openChat(meetingsChat(question, answered({ id: "a1", state: "not_found", coverage })));
  expect(within(exchange(question.text)).getByText(line)).toBeInTheDocument();
});

it("a talk's lookup shows the words said, then its points, also when it was cut off", async () => {
  const points = [{ text: "Launch moves to October 14.", meetings: [], lines: [] }];
  const text = "Let me look. It's the fourteenth.";
  await openChat({ chat: CHAT, meter: null, messages: [QUESTION, answered({ id: "a1", coverage: NOTES, text, points, spoken: true, state: "cut" })] });
  const answer = exchange(QUESTION.text);
  expect(within(answer).getByText(text)).toBeInTheDocument();
  expect(within(answer).getByText("Launch moves to October 14.")).toBeInTheDocument();
  expect(within(answer).getByText("Cut off")).toBeInTheDocument();
});
