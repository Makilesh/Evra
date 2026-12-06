import { createHash } from "node:crypto";
import { expect, it } from "vitest";
import { withCsp } from "../csp";

// The built page is one file (vite-plugin-singlefile), so its script is inline: the policy lets
// that script run by its hash, and nothing else load. pywebview builds its bridge functions with
// new Function, so eval stays allowed (webview/js/api.js); everything else is shut.
const BUILT = `<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <title>App</title>
    <script type="module" crossorigin>console.log("app");</script>
    <style rel="stylesheet" crossorigin>body{color:red}</style>
  </head>
  <body><div id="root"></div></body>
</html>`;

const sha = (text: string) => `'sha256-${createHash("sha256").update(text, "utf8").digest("base64")}'`;

function policyOf(html: string): Map<string, string[]> {
  const content = /<meta http-equiv="Content-Security-Policy" content="([^"]+)">/.exec(html)?.[1];
  expect(content).toBeDefined();
  return new Map(
    content!.split(";").map((part) => {
      const [name, ...values] = part.trim().split(/\s+/);
      return [name, values];
    }),
  );
}

it("lets the page's own script run by its hash, and nothing load from anywhere", () => {
  const html = withCsp(BUILT);
  const policy = policyOf(html);
  expect(policy.get("default-src")).toEqual(["'none'"]);
  expect(policy.get("script-src")).toEqual(["'unsafe-eval'", sha('console.log("app");')]);
  expect(policy.get("style-src")).toEqual(["'unsafe-inline'"]);
  expect(policy.get("img-src")).toEqual(["data:"]);
  expect(policy.get("font-src")).toEqual(["data:"]);
  expect(policy.get("connect-src")).toEqual(["'none'"]);
  expect(policy.get("base-uri")).toEqual(["'none'"]);
  expect(policy.get("form-action")).toEqual(["'none'"]);
  // right after the charset, before anything the policy covers
  expect(html.indexOf("Content-Security-Policy")).toBeGreaterThan(html.indexOf('<meta charset="UTF-8" />'));
  expect(html.indexOf("Content-Security-Policy")).toBeLessThan(html.indexOf("<script"));
});

it("refuses a page that still loads a script from a file: the policy would block it", () => {
  const external = BUILT.replace('<script type="module" crossorigin>', '<script type="module" src="/assets/app.js">');
  expect(() => withCsp(external)).toThrow(/inline/);
  expect(() => withCsp(BUILT.replace('<meta charset="UTF-8" />', ""))).toThrow(/charset/);
});
