import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";

// jsdom loads no CSS (and vitest blanks CSS imports), so the rules that keep the window from
// scrolling as a whole are pinned as text, read from disk. html and body never scroll; #root
// holds and clips every sr-only (absolute) element that no closer ancestor positions, so a
// time-tab jump (scrollIntoView) has no page to move.
const css = readFileSync(join(__dirname, "index.css"), "utf8");

it("never lets the window scroll as a whole", () => {
  expect(css).toMatch(/html,\s*body\s*\{\s*overflow:\s*hidden;\s*\}/);
  expect(css).toMatch(/#root\s*\{\s*position:\s*relative;\s*overflow:\s*clip;\s*\}/);
});

// The head above a meeting is a size container: on a narrow strip (the smallest windows) the
// tabs close up, then Copy as Markdown folds to its icon, its words kept as its name.
it("fits a meeting's tabs and Copy into a narrow strip", () => {
  expect(css).toMatch(/\.meeting-head\s*\{\s*container:\s*meeting-head\s*\/\s*inline-size;\s*\}/);
  expect(css).toMatch(/@container meeting-head \(width < 35rem\)\s*\{\s*\.tabs\s*\{\s*gap:\s*20px;\s*\}/);
  expect(css).toMatch(/@container meeting-head \(width < 33rem\)\s*\{\s*\.copy-label\s*\{[^}]*clip-path:\s*inset\(50%\);/);
});

// The Assistant page is a size container: from 68rem of page the Chats list is a column at its
// right and the head's Chats and New chat step aside; narrower, the list is a panel. A head
// narrower than 36rem folds those two to their icons; a box narrower than 34rem puts the switch on
// its own row; a sheet narrower than 600px folds Jump to latest to its arrow.
it("lays the Assistant out by the room its page, head, box and sheet have", () => {
  expect(css).toMatch(/\.assistant\s*\{\s*container:\s*assistant\s*\/\s*inline-size;/);
  expect(css).toMatch(/@container assistant \(width >= 68rem\)\s*\{[^@]*\.chats\s*\{[^}]*display:\s*flex;/);
  expect(css).toMatch(/@container assistant \(width >= 68rem\)\s*\{[^@]*\.head-actions\s*\{\s*display:\s*none;/);
  expect(css).toMatch(/@container assistant-head \(width < 36rem\)\s*\{[^@]*\.fold-label\s*\{[^}]*clip-path:\s*inset\(50%\);/);
  expect(css).toMatch(/@container assistant-box \(width < 34rem\)\s*\{[^@]*grid-template-areas:\s*"switch switch switch"/);
  expect(css).toMatch(/@container \(width < 600px\)\s*\{[^@]*\.jump-label\s*\{[^}]*clip-path:\s*inset\(50%\);/);
});

// The band leaves a settling answer with the row's 140ms fill change, unless motion is reduced.
it("fades an Assistant answer's band as it settles", () => {
  expect(css).toMatch(
    /@media \(prefers-reduced-motion: no-preference\)\s*\{[^@]*\.answer-fill\s*\{\s*transition:\s*background-color 140ms var\(--ease-out\);/,
  );
});

// Tailwind's transition-colors animates outline-color too, so a ring whose colour arrived with
// the focus faded in. Every element holds the ring's colour at rest; focus only turns it on.
it("gives every element the ring's colour at rest, so a focus ring never fades in", () => {
  expect(css).toMatch(/\*\s*\{\s*outline-color:\s*var\(--rule\);\s*\}/);
  expect(css).toMatch(/:focus-visible\s*\{\s*outline:\s*2px solid var\(--rule\);/);
});

// Tailwind puts its utilities in a later layer than the components above, so a utility always
// beats a component rule, whatever its selector. A class whose display these rules set (to hide or
// show it by the room it has) must not also carry a display utility, or the rule never applies:
// the head's New chat and Chats stayed beside the Chats column that way.
const DISPLAY_UTILITY = /^(?:[a-z0-9-]+:)*(?:flex|inline-flex|grid|inline-grid|block|inline-block|inline|hidden|contents)$/;

function sources(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) return sources(path);
    return entry.name.endsWith(".tsx") && !entry.name.includes(".test.") ? [path] : [];
  });
}

it("never gives a class whose display the CSS sets a display utility too", () => {
  const styled = new Set([...css.matchAll(/\.([a-z][a-z0-9-]*)[^{};]*\{[^}]*display:/g)].map((m) => m[1]));
  const clashes: string[] = [];
  for (const file of sources(__dirname)) {
    for (const [, names] of readFileSync(file, "utf8").matchAll(/className=(?:\{[^"`]*)?["`]([^"`]*)["`]/g)) {
      const tokens = names.split(/\s+/);
      const own = tokens.filter((t) => styled.has(t));
      const utility = tokens.filter((t) => DISPLAY_UTILITY.test(t));
      if (own.length > 0 && utility.length > 0) clashes.push(`${file.slice(__dirname.length + 1)}: ${own.join(" ")} + ${utility.join(" ")}`);
    }
  }
  expect(clashes).toEqual([]);
});
