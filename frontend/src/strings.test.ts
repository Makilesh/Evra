import { afterEach, describe, expect, it } from "vitest";
import type { AskFailureReason, Stage } from "@/bridge";
import {
  askFailureText,
  askRefusalText,
  canAskAgain,
  canRetry,
  noteFailureText,
  setEngineKind,
  size,
  sizeOfBytes,
  strings,
} from "@/strings";

describe("cloud_model failure", () => {
  it("says what happened and what to do", () => {
    expect(noteFailureText("cloud_model")).toBe(
      "That model runs in Ollama's cloud. Evra only uses models on this PC: choose another note model in Settings.",
    );
  });

  it("can be retried once another model is chosen", () => {
    expect(canRetry("cloud_model")).toBe(true); // the owner picks another model, then retries
    expect(canRetry("timeout")).toBe(true);
    expect(canRetry("too_long")).toBe(false);
  });
});

describe("asking", () => {
  const reasons: AskFailureReason[] = [
    "engine_down",
    "ollama_down",
    "model_missing",
    "cloud_model",
    "too_long",
    "cut_off",
    "invalid",
    "nothing_supported",
    "timeout",
    "no_transcript",
    "llm_error",
    "interrupted",
  ];

  it("explains a failed question in answer words, sharing the Ollama texts with the note", () => {
    expect(askFailureText("interrupted")).toBe("Evra closed before it answered. Ask again.");
    expect(askFailureText("too_long")).toBe("This question needs more room than the model's settings allow.");
    expect(askFailureText("cut_off")).toBe("The model ran out of room while answering.");
    expect(askFailureText("invalid")).toBe("The model didn't return a valid answer.");
    expect(askFailureText("timeout")).toBe("The model took too long to answer.");
    expect(askFailureText("ollama_down")).toBe(noteFailureText("ollama_down"));
    expect(askFailureText("model_missing")).toBe(
      "The note model isn't installed in Ollama. Choose another in Settings, or install it with ollama pull.",
    );
    for (const reason of [...reasons, undefined]) {
      // "note model" names the setting; a note itself is never what failed here
      expect(askFailureText(reason)).not.toMatch(/\bnote\b(?! model)/i);
    }
  });

  it("says why a question was not asked", () => {
    expect(askRefusalText("invalid")).toBe("Type a question of up to 500 characters.");
    expect(askRefusalText("busy")).toBe("Evra is still answering another question.");
    expect(askRefusalText("recording")).toBe("You can ask once the recording ends.");
    expect(askRefusalText("note")).toBe("You can ask once the note is written.");
    expect(askRefusalText("no_transcript")).toBe("There's no transcript to ask about yet.");
  });

  it("offers to ask again only where asking again can help", () => {
    expect(canAskAgain("too_long")).toBe(false);
    expect(canAskAgain("no_transcript")).toBe(false);
    for (const reason of reasons.filter((r) => r !== "too_long" && r !== "no_transcript")) {
      expect(canAskAgain(reason)).toBe(true);
    }
    expect(canAskAgain(undefined)).toBe(true);
  });
});

describe("a meeting too long for a note", () => {
  it("says so and what the owner can still do, without Retry", () => {
    expect(noteFailureText("too_long")).toBe("This meeting is too long for a note. You can still ask about it.");
    expect(canRetry("too_long")).toBe(false);
  });
});

describe("note stages", () => {
  it("names the part of a long call being read, then the combining", () => {
    expect(strings.stages("part:2:6")).toBe("Reading part 2 of 6…");
    expect(strings.stages("part:1:1")).toBe("Reading part 1 of 1…");
    expect(strings.stages("combining")).toBe("Putting the note together…");
    expect(strings.stages("linking")).toBe("Linking your notes…");
    expect(strings.stages("writing")).toBe("Writing note…");
    expect(strings.stages("items")).toBe("Listing action items…");
    expect(strings.stages("part:x:2")).toBeUndefined();
    expect(strings.stages("something new")).toBeUndefined();
  });
});

describe("the Assistant's counts", () => {
  it("agree with their numbers", () => {
    expect(strings.countLine("promises", 4, 3, "16–22 Nov")).toBe("4 open promises from 3 meetings, 16–22 Nov");
    expect(strings.countLine("promises", 1, 1, "all dates")).toBe("1 open promise from 1 meeting, all dates");
    expect(strings.countLine("promises", 0, 0, "16–22 Nov")).toBe("No open promises, 16–22 Nov");
    expect(strings.countLine("decisions", 2, 1, "9–15 Nov")).toBe("2 decisions from 1 meeting, 9–15 Nov");
    expect(strings.countLine("open_questions", 1, 2, "all dates")).toBe("1 open question from 2 meetings, all dates");
    expect(strings.countLine("meetings", 1, 1, "all dates")).toBe("1 meeting, all dates");
    expect(strings.countLine("meetings", 0, 0, "16–22 Nov")).toBe("No meetings, 16–22 Nov");
    expect(strings.doneSince(2)).toBe("2 done or set aside since");
  });

  it("say overdue and whose promises when the list is only those", () => {
    const line = (n: number, side: "you" | "them" | "both", overdue: boolean) =>
      strings.countLine("promises", n, 7, "all dates", { side, overdue });
    expect(line(13, "both", true)).toBe("13 overdue promises from 7 meetings, all dates");
    expect(line(1, "both", true)).toBe("1 overdue promise from 7 meetings, all dates");
    expect(line(0, "both", true)).toBe("No overdue promises, all dates");
    expect(line(4, "you", false)).toBe("4 open promises of yours from 7 meetings, all dates");
    expect(line(4, "them", false)).toBe("4 open promises to you from 7 meetings, all dates");
    expect(line(2, "you", true)).toBe("2 overdue promises of yours from 7 meetings, all dates");
    expect(line(0, "them", true)).toBe("No overdue promises to you, all dates");
    expect(line(4, "both", false)).toBe("4 open promises from 7 meetings, all dates");
    // only promises have a side
    expect(strings.countLine("decisions", 2, 1, "9–15 Nov", { side: "you", overdue: false })).toBe(
      "2 decisions from 1 meeting, 9–15 Nov",
    );
  });

  it("say what was read: notes, or the lines of meetings", () => {
    expect(strings.coverage(9, "1–30 Nov", 3, "notes")).toBe("Searched 9 meetings · 1–30 Nov · read 3 notes");
    expect(strings.coverage(1, "all dates", 1, "notes")).toBe("Searched 1 meeting · all dates · read 1 note");
    expect(strings.coverage(9, "1–30 Nov", 1, "lines")).toBe("Searched 9 meetings · 1–30 Nov · read lines from 1 meeting");
    expect(strings.notFound(8, "1–30 Nov")).toBe("Searched 8 meetings, 1–30 Nov: nothing on this.");
    expect(strings.notFound(1, "all dates")).toBe("Searched 1 meeting, all dates: nothing on this.");
    expect(strings.pointsRemoved(4, "notes")).toBe("4 points removed: not in the notes");
    expect(strings.pointsRemoved(1, "lines")).toBe("1 point removed: not in what was said");
  });

  it("name each step of an answer", () => {
    const step = (stage: Stage, count: number | null, source: "notes" | "lines" = "notes") =>
      strings.assistantStage(stage, count, source);
    expect(step("planning", null)).toBe("Planning");
    expect(step("reading", 3)).toBe("Reading 3 notes");
    expect(step("reading", 1)).toBe("Reading 1 note");
    expect(step("reading", null)).toBe("Reading notes"); // a catch-up
    expect(step("reading", 2, "lines")).toBe("Reading lines from 2 meetings");
    expect(step("checking", 4)).toBe("Checking 4 points");
    expect(step("checking", 1)).toBe("Checking 1 point");
    expect(step("folding", null)).toBe("Folding earlier turns");
    expect(step("writing", null)).toBe("Writing");
    expect(step("loading", null)).toBe("Loading the model…");
    expect(step("searching", 1)).toBe("Looking up 1 source");
    expect(step("searching", 3)).toBe("Looking up 3 sources");
    expect(step("searching", null)).toBe("Looking it up");
  });
});

describe("the person behind a meeting's 'with' line", () => {
  it("names them in the rename and remove controls", () => {
    expect(strings.renameEverywhere("Priya")).toBe("Rename Priya everywhere");
    expect(strings.removeFromAll("Priya")).toBe("Remove Priya from all meetings");
    expect(strings.removeConfirm("Priya")).toBe("Remove Priya from all meetings? They will show as Them again.");
    expect(strings.removeFailed).toBe("Evra couldn't remove them. Try again.");
  });
});

describe("Evra's own AI engine", () => {
  afterEach(() => setEngineKind("external"));

  it("says the engine isn't set up, and where to set it up, without naming Ollama", () => {
    expect(noteFailureText("engine_down")).toBe(
      "Evra's AI engine isn't set up, or didn't start. Set up AI models in Settings, then try again.",
    );
    expect(canRetry("engine_down")).toBe(true);
  });

  it("speaks of Evra's engine, not the owner's Ollama, once setup installed it", () => {
    setEngineKind("managed");
    expect(noteFailureText("ollama_down")).toBe("Evra's AI engine stopped. Try again to start it.");
    expect(noteFailureText("model_missing", "qwen3.5:9b")).toBe("The note model isn't downloaded. Set up AI models in Settings.");
    expect(askFailureText("model_missing")).toBe("The note model isn't downloaded. Set up AI models in Settings.");
    for (const reason of ["ollama_down", "model_missing", "engine_down"] as const) {
      expect(noteFailureText(reason)).not.toMatch(/ollama/i);
    }
  });

  it("keeps the Ollama texts for the owner's own Ollama", () => {
    expect(noteFailureText("ollama_down")).toMatch(/^Ollama isn't running/);
    expect(noteFailureText("model_missing", "qwen3.5:9b")).toBe("The note model isn't installed. Run: ollama pull qwen3.5:9b");
  });
});

describe("download sizes", () => {
  it("read in MB below a GB, and in GB with one decimal above", () => {
    expect(size(740)).toBe("740 MB");
    expect(size(8_022)).toBe("8.0 GB");
    expect(size(12_345)).toBe("12.3 GB");
    expect(size(120_400)).toBe("120 GB"); // a disk's free space: no decimal that big
    expect(size(0.4)).toBe("1 MB"); // never "0 MB" for something still to download
    expect(sizeOfBytes(0)).toBe("0 MB"); // though nothing has come yet
    expect(sizeOfBytes(1)).toBe("1 MB");
  });
});
