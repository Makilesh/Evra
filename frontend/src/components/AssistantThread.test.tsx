import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { emit, setApiForTests, type AssistantOk } from "@/bridge";
import { CHAT, TODAY, chatMessage } from "@/test/fakeApi";
import { QUESTION, WRITING, delta, exchange, field, openAssistant, openChat, updated } from "@/test/assistantPage";

// the page reads each date's year against the clock: pinned, it reads the same in any year
beforeEach(() => vi.setSystemTime(TODAY));
afterEach(() => {
  vi.useRealTimers();
  setApiForTests(null);
});

/** The thread's scroller with a layout: `height` tall in a 100px view, scrolled to the top. */
function scrollBox(height: number) {
  const box = screen.getByTestId("thread-scroll");
  let top = 0;
  Object.defineProperty(box, "scrollHeight", { configurable: true, get: () => height });
  Object.defineProperty(box, "clientHeight", { configurable: true, get: () => 100 });
  Object.defineProperty(box, "scrollTop", { configurable: true, get: () => top, set: (v: number) => { top = v; } });
  return { box, top: () => top, setTop: (v: number) => { top = v; } };
}

it("a General answer streams, follows the bottom, and Jump to latest appears after scrolling up", async () => {
  await openChat(WRITING);
  const answer = exchange(QUESTION.text);
  expect(answer).toHaveTextContent("General · not from your meetings or the web");
  expect(answer).toHaveTextContent("Reciprocal");
  const scroll = scrollBox(500);
  delta(3, " rank");
  expect(within(answer).getByText("Reciprocal rank")).toBeInTheDocument();
  expect(scroll.top()).toBe(500); // at the bottom, it follows
  expect(screen.queryByRole("button", { name: "Jump to latest" })).toBeNull();

  scroll.setTop(0); // the owner scrolls up
  fireEvent.scroll(scroll.box);
  expect(await screen.findByRole("button", { name: "Jump to latest" })).toBeInTheDocument();
  delta(4, " fusion");
  expect(within(answer).getByText("Reciprocal rank fusion")).toBeInTheDocument();
  expect(scroll.top()).toBe(0); // it stays where the owner is

  scroll.setTop(375); // back within 40px of the bottom: it follows again
  fireEvent.scroll(scroll.box);
  await waitFor(() => expect(screen.queryByRole("button", { name: "Jump to latest" })).toBeNull());
  delta(5, " merges");
  expect(scroll.top()).toBe(500);

  scroll.setTop(0);
  fireEvent.scroll(scroll.box);
  await userEvent.click(await screen.findByRole("button", { name: "Jump to latest" }));
  expect(scroll.top()).toBe(500);
  expect(screen.queryByRole("button", { name: "Jump to latest" })).toBeNull();
});

it("a My meetings answer taller than the view lands with its question at the top", async () => {
  const question = chatMessage({ id: "q1", role: "user", mode: "meetings", state: "sent", text: "What did we decide?" });
  const asking = chatMessage({ id: "a1", mode: "meetings", state: "asking", stage: "planning", seq: 1 });
  await openChat({ chat: { ...CHAT, mode: "meetings", replying: true }, messages: [question, asking], meter: null });
  const scroll = scrollBox(900);
  const block = exchange(question.text);
  Object.defineProperty(block, "offsetHeight", { configurable: true, get: () => 600 });
  const scrolled = vi.spyOn(block, "scrollIntoView");
  const points = [{ text: "Launch moves to October 14.", meetings: [], lines: [] }];
  updated(chatMessage({ id: "a1", mode: "meetings", kind: "topic", state: "answered", points }));
  expect(scrolled).toHaveBeenCalledWith({ block: "start" });
  expect(scroll.top()).toBe(0); // not to the foot
  expect(await screen.findByRole("button", { name: "Jump to latest" })).toBeInTheDocument();
});

it("a General answer that lands stays with its end, as it was followed", async () => {
  await openChat(WRITING);
  const scroll = scrollBox(900);
  const block = exchange(QUESTION.text);
  Object.defineProperty(block, "offsetHeight", { configurable: true, get: () => 600 });
  const scrolled = vi.spyOn(block, "scrollIntoView");
  updated(chatMessage({ id: "a1", kind: "answer", state: "answered", text: "Reciprocal rank fusion merges rankings." }));
  expect(scrolled).not.toHaveBeenCalled();
  expect(scroll.top()).toBe(900);
  expect(screen.queryByRole("button", { name: "Jump to latest" })).toBeNull();
});

it("an answer settles in the block it was written in, so the band leaves it as a fill change", async () => {
  const question = chatMessage({ id: "q1", role: "user", mode: "meetings", state: "sent", text: "What did we decide?" });
  const asking = chatMessage({ id: "a1", mode: "meetings", state: "asking", stage: "planning", seq: 1 });
  await openChat({ chat: { ...CHAT, mode: "meetings", replying: true }, messages: [question, asking], meter: null });
  const fill = exchange(question.text).querySelector(".answer-fill");
  expect(fill).toHaveAttribute("data-joined");
  expect(fill).toHaveClass("bg-band");
  const points = [{ text: "Launch moves to October 14.", meetings: [], lines: [] }];
  updated(chatMessage({ id: "a1", mode: "meetings", kind: "topic", state: "answered", points, seq: 2 }));
  expect(exchange(question.text).querySelector(".answer-fill")).toBe(fill); // the same element
  expect(fill).not.toHaveAttribute("data-joined");
  expect(fill).not.toHaveClass("bg-band");
  expect(fill).toHaveTextContent("Launch moves to October 14.");
});

it("Stop shows Stopped at once", async () => {
  const stop_reply = vi.fn(() => new Promise<AssistantOk>(() => {})); // Python has not answered yet
  await openChat(WRITING, { stop_reply });
  await userEvent.click(screen.getByRole("button", { name: "Stop" }));
  const answer = exchange(QUESTION.text);
  expect(within(answer).getByText("Stopped")).toBeInTheDocument();
  expect(within(answer).getByText("Reciprocal")).toBeInTheDocument(); // what it had written stays
  expect(stop_reply).toHaveBeenCalledWith("a1");
  expect(screen.getByRole("button", { name: "Send" })).toBeInTheDocument();
  // a stopped General answer keeps its Copy and its Regenerate
  expect(within(answer).getByRole("button", { name: "Copy" })).toBeInTheDocument();
  expect(within(answer).getByRole("button", { name: "Regenerate" })).toBeEnabled();
});

it("says why a My meetings answer stopped before it wrote anything", async () => {
  const question = chatMessage({ id: "q1", role: "user", mode: "meetings", state: "sent", text: "What did we say about hiring?" });
  const asking = chatMessage({ id: "a1", mode: "meetings", state: "asking", stage: "planning", stages: [{ stage: "planning", count: null }], seq: 1 });
  await openChat({ chat: { ...CHAT, mode: "meetings", replying: true }, messages: [question, asking], meter: null });
  const answer = exchange(question.text);
  expect(answer).toHaveTextContent("Planning"); // the stage it is on
  updated({ ...asking, state: "stopped", reason: "recording", stage: null, seq: 2 });
  expect(within(answer).getByText("Stopped: a recording started.")).toBeInTheDocument();
});

it("shows Loading the model while it loads, and never as a step", async () => {
  const question = chatMessage({ id: "q1", role: "user", mode: "meetings", state: "sent", text: "What did we say about hiring?" });
  const loading = chatMessage({ id: "a1", mode: "meetings", state: "asking", stage: "loading", stages: [{ stage: "planning", count: null }, { stage: "loading", count: null }], seq: 2 });
  await openChat({ chat: { ...CHAT, mode: "meetings", replying: true }, messages: [question, loading], meter: null });
  const answer = exchange(question.text);
  expect(answer).toHaveTextContent("Loading the model…");
  updated({ ...loading, stage: "reading", stages: [...loading.stages, { stage: "reading", count: 1 }], seq: 3 });
  expect(answer).toHaveTextContent("Reading 1 note");
  updated(
    chatMessage({
      id: "a1",
      mode: "meetings",
      kind: "topic",
      state: "answered",
      stages: [...loading.stages, { stage: "reading", count: 1 }, { stage: "checking", count: 2 }],
      coverage: { searched: 9, read: 1, from: "2026-11-01", to: "2026-11-30", source: "notes" },
      points: [{ text: "Two backend roles open this quarter.", meetings: [], lines: [] }],
    }),
  );
  expect(answer).toHaveTextContent("Searched 9 meetings · 1–30 Nov · read 1 note");
  const steps = within(answer).getByRole("button", { name: "Steps" });
  expect(steps).toHaveAttribute("aria-expanded", "false"); // folded
  await userEvent.click(steps);
  expect(answer).toHaveTextContent("Planning · Reading 1 note · Checking 2 points");
  expect(answer).not.toHaveTextContent("Loading the model");
});

it("the live region says Writing then Answer ready", async () => {
  await openAssistant();
  const region = screen.getByRole("status");
  expect(region).toBeEmptyDOMElement();
  await userEvent.click(screen.getByRole("radio", { name: "General" }));
  await userEvent.type(field(), "Explain rank fusion{Enter}");
  await waitFor(() => expect(region).toHaveTextContent("Writing…"));
  updated(chatMessage({ id: "a1", state: "streaming", stage: "writing", seq: 1 }));
  delta(2, "Reciprocal rank fusion merges rankings.");
  expect(region).toHaveTextContent("Writing…"); // never the words as they arrive
  updated(chatMessage({ id: "a1", kind: "answer", state: "answered", text: "Reciprocal rank fusion merges rankings." }));
  expect(region).toHaveTextContent("Answer ready");
});

/** An answer being said: the first six characters of it have begun to sound. */
const SAID = chatMessage({ id: "a1", state: "streaming", text: "Okay, so who decides?", said: 6, spoken: true, seq: 3 });

it("words not yet spoken are muted, and none once the answer is only shown", async () => {
  await openChat({ ...WRITING, messages: [QUESTION, SAID] });
  const answer = exchange(QUESTION.text);
  expect(within(answer).getByText("so who decides?")).toHaveClass("text-muted");
  expect(answer).toHaveTextContent("Okay, so who decides?");
  updated({ ...SAID, said: 21, seq: 4 });
  expect(answer.querySelector(".answer-fill span.text-muted")).toBeNull();
  updated({ ...SAID, said: undefined, seq: 5 }); // the voice failed: it is there to be read
  expect(within(answer).getByText("Okay, so who decides?")).toBeInTheDocument();
  expect(answer.querySelector(".answer-fill span.text-muted")).toBeNull();
});

it("a cut answer keeps what was heard, marked as cut off", async () => {
  await openChat({ ...WRITING, messages: [QUESTION, SAID] });
  updated(chatMessage({ id: "a1", kind: "answer", state: "cut", text: "Okay,", spoken: true }));
  const answer = exchange(QUESTION.text);
  expect(within(answer).getByText("Okay,")).toBeInTheDocument();
  expect(within(answer).getByText("Cut off")).toBeInTheDocument();
  expect(within(answer).getByRole("button", { name: "Copy" })).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent("Cut off");
});

it("a skipped answer says so, with nothing to copy, and is not read out as ready", async () => {
  await openChat({ ...WRITING, messages: [QUESTION, { ...SAID, text: "", said: 0 }] });
  updated(chatMessage({ id: "a1", kind: "answer", state: "skipped", spoken: true }));
  const answer = exchange(QUESTION.text);
  expect(within(answer).getByText("Skipped")).toBeInTheDocument();
  expect(within(answer).queryByRole("button")).toBeNull();
  expect(answer).not.toHaveTextContent("General ·");
  expect(screen.getByRole("status")).toHaveTextContent("Skipped");
  expect(screen.getByRole("status")).not.toHaveTextContent("Answer ready");
});

it("an answer that was said is not read out as written or ready", async () => {
  await openChat({ ...WRITING, messages: [] });
  act(() => {
    emit("talk.turn", { chat_id: "c1", question: { ...QUESTION, spoken: true }, answer: { ...SAID, text: "", said: 0, seq: 1 } });
  });
  expect(exchange(QUESTION.text)).toBeInTheDocument();
  expect(screen.getByRole("status")).toBeEmptyDOMElement();
  updated(chatMessage({ id: "a1", kind: "answer", state: "answered", text: "Okay, so who decides?", spoken: true }));
  expect(screen.getByRole("status")).toBeEmptyDOMElement();
});
