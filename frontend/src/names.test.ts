import { readdirSync, readFileSync } from "node:fs";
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

/** The app's own source: every .ts and .tsx file under src, but not the tests or their helpers. */
function appSources(): string[] {
  const files = readdirSync(__dirname, { recursive: true, encoding: "utf8" });
  return files.filter(
    (file) => /\.tsx?$/.test(file) && !/\.test\.tsx?$/.test(file) && !/^test[\\/]/.test(file) && !file.endsWith(".d.ts"),
  );
}

/** Source with its comments taken out: they may name the product, as identifiers like useEvra do. */
function withoutComments(source: string): string {
  return source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:])\/\/.*$/gm, "$1");
}

it("spells the product name nowhere in the app's source, only in its comments", () => {
  const word = new RegExp(`\\b${name}\\b`);
  const files = appSources();
  expect(files).toContain("strings.ts");
  expect(files.length).toBeGreaterThan(30);
  expect(files.filter((file) => word.test(withoutComments(readFileSync(join(__dirname, file), "utf8"))))).toEqual([]);
  // the check sees a spelled name, and passes a comment
  expect(word.test(withoutComments(`const hint = "Open ${name}"; // ${name}`))).toBe(true);
  expect(word.test(withoutComments(`/* ${name} */ const useThing = 1; // about ${name}`))).toBe(false);
});
