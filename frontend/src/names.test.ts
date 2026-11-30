import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, it } from "vitest";
import { strings } from "@/strings";

// The product name lives only in src/evra/constants.py (BUILD.md header). The build reads it from
// there (vite.config.ts): strings.ts says __APP_NAME__, index.html says %APP_NAME%.
const constants = readFileSync(join(__dirname, "..", "..", "src", "evra", "constants.py"), "utf8");
const name = /^APP_NAME = "([^"]+)"$/m.exec(constants)?.[1] ?? "";

it("takes the product name from constants.py, and never spells it out", () => {
  expect(name).not.toBe("");
  expect(readFileSync(join(__dirname, "strings.ts"), "utf8")).not.toContain(name);
  const html = readFileSync(join(__dirname, "..", "index.html"), "utf8");
  expect(html).not.toContain(name);
  expect(html).toContain("<title>%APP_NAME%</title>");
  expect(strings.bridgeDown).toBe(`${name} couldn't reach its Python side. Close the window and start ${name} again.`);
});
