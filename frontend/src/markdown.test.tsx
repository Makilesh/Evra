import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Markdown } from "@/markdown";

afterEach(() => {
  Reflect.deleteProperty(navigator, "clipboard");
});

function show(text: string): HTMLElement {
  return render(<Markdown text={text} />).container;
}

it("parts paragraphs, and keeps a line break within one", () => {
  const box = show("First line\nsame paragraph\n\nSecond paragraph");
  expect([...box.querySelectorAll("p")].map((p) => p.innerHTML)).toEqual(["First line<br>same paragraph", "Second paragraph"]);
});

it("draws # to ### as headings, and #word as text", () => {
  show("# One\n## Two\n### Three\n#hashtag stays text");
  expect(screen.getAllByRole("heading").map((h) => h.textContent)).toEqual(["One", "Two", "Three"]);
  expect(screen.getByText("#hashtag stays text").tagName).toBe("P");
});

it("draws bold, italic and code inline", () => {
  const box = show(
    "A **bold** word, *one* and _two_ in italics, `npm ci` as code, and snake_case_name or file_name_.txt as they are.",
  );
  expect([...box.querySelectorAll("strong")].map((e) => e.textContent)).toEqual(["bold"]);
  expect([...box.querySelectorAll("em")].map((e) => e.textContent)).toEqual(["one", "two"]);
  expect([...box.querySelectorAll("code")].map((e) => e.textContent)).toEqual(["npm ci"]);
  expect(box.textContent).toBe(
    "A bold word, one and two in italics, npm ci as code, and snake_case_name or file_name_.txt as they are.",
  );
});

it("keeps escaped marks as text", () => {
  const box = show("\\*not em\\* and \\`not code\\`");
  expect(box.querySelector("em")).toBeNull();
  expect(box.querySelector("code")).toBeNull();
  expect(box.textContent).toBe("*not em* and `not code`");
});

it("draws fenced code, each block with its own Copy", async () => {
  const writeText = vi.fn(async (_text: string) => {});
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
  const box = show("Install:\n\n```bash\nnpm ci\n```\n\nThen:\n\n~~~\nnpm test -- **as typed**\n~~~");
  expect([...box.querySelectorAll("pre code")].map((c) => c.textContent)).toEqual(["npm ci", "npm test -- **as typed**"]);
  const copies = screen.getAllByRole("button", { name: "Copy" });
  expect(copies).toHaveLength(2);
  fireEvent.click(copies[1]);
  expect(await screen.findByRole("button", { name: "Copied" })).toBe(copies[1]);
  expect(writeText).toHaveBeenCalledWith("npm test -- **as typed**");
});

it("draws -, * and 1. lists, one level nested", () => {
  show("- one\n- two\n  - two a\n    - two b, deeper\n\n1. first\n2. second\n\nThen:\n\n3. third\n\n* star");
  const lists = screen.getAllByRole("list");
  expect(lists.map((list) => list.tagName)).toEqual(["UL", "UL", "OL", "OL", "UL"]);
  const [dashes, nested, numbered, more, stars] = lists;
  const items = (list: HTMLElement) => [...list.children].map((li) => li.firstElementChild?.textContent);
  expect(items(dashes)).toEqual(["one", "two"]);
  expect(nested.parentElement?.closest("ul")).toBe(dashes);
  expect(items(nested)).toEqual(["two a", "two b, deeper"]); // a deeper level joins the nested one
  expect(items(numbered)).toEqual(["first", "second"]);
  expect(items(more)).toEqual(["third"]);
  expect(more).toHaveAttribute("start", "3");
  expect(items(stars)).toEqual(["star"]);
});

it("draws a quote and a rule", () => {
  const box = show("> Keep it **short**.\n> Two lines.\n\n---\n\nAfter the rule");
  const quote = box.querySelector("blockquote");
  expect(quote?.textContent).toBe("Keep it short.Two lines.");
  expect(quote?.querySelector("strong")?.textContent).toBe("short");
  expect(screen.getByRole("separator").tagName).toBe("HR");
  expect(screen.getByText("After the rule").tagName).toBe("P");
});

it("draws a table, its heads and its rows", () => {
  show("| Who | What | Due |\n| :-- | :-: | --: |\n| You | The **deck** | Fri |\n| Them | Notes |");
  expect(screen.getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual(["Who", "What", "Due"]);
  const rows = screen.getAllByRole("row").slice(1);
  expect(rows.map((row) => within(row).getAllByRole("cell").map((cell) => cell.textContent))).toEqual([
    ["You", "The deck", "Fri"],
    ["Them", "Notes", ""],
  ]);
  expect(screen.getByRole("cell", { name: "The deck" }).querySelector("strong")).not.toBeNull();
});

it("shows <script>alert(1)</script> as text", () => {
  const box = show("Before <script>alert(1)</script> after <b>this</b>");
  expect(box.querySelector("script")).toBeNull();
  expect(box.querySelector("b")).toBeNull();
  expect(box.textContent).toBe("Before <script>alert(1)</script> after <b>this</b>");
});

it("makes no img for ![x](http://a/b.png) and no a for [a](http://x)", () => {
  const box = show("![x](http://a/b.png)\n\nSee [a](http://x), or https://example.com as it is.");
  expect(box.querySelector("img")).toBeNull();
  expect(box.querySelector("a")).toBeNull();
  expect([...box.querySelectorAll("p")].map((p) => p.textContent)).toEqual([
    "x",
    "See a (http://x), or https://example.com as it is.",
  ]);
});

it("shows a link that is its own address once", () => {
  expect(show("At [https://x.org](https://x.org).").textContent).toBe("At https://x.org.");
});

it("draws an unclosed fence as code to the end, as it streams", () => {
  const box = show("Here:\n```python\nprint('hi')\n# not a heading");
  expect(box.querySelector("pre code")?.textContent).toBe("print('hi')\n# not a heading");
  expect(screen.queryByRole("heading")).toBeNull();
});
