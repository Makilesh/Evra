// The built page's Content Security Policy (BUILD.md §4.3). The page is one file
// (vite-plugin-singlefile), so its script is inline and runs by its hash; nothing loads from
// anywhere, the network included. pywebview builds its bridge functions with `new Function`
// (webview/js/api.js), so eval stays allowed: without it the page can't reach Python.
import { createHash } from "node:crypto";

const SCRIPT = /<script\b([^>]*)>([\s\S]*?)<\/script>/g;
const CHARSET = '<meta charset="UTF-8" />';

/** The page with its policy, a meta right after the charset, before anything the policy covers.
 *  Throws for a page that still loads a script from a file, or has no charset to follow. */
export function withCsp(html: string): string {
  const hashes = [...html.matchAll(SCRIPT)].map(([, attributes, body]) => {
    if (/\bsrc=/.test(attributes)) throw new Error("every script must be inline: the policy allows no file");
    return `'sha256-${createHash("sha256").update(body, "utf8").digest("base64")}'`;
  });
  if (!html.includes(CHARSET)) throw new Error(`the page has no ${CHARSET} to put the policy after`);
  const policy = [
    "default-src 'none'",
    `script-src 'unsafe-eval' ${hashes.join(" ")}`,
    "style-src 'unsafe-inline'",
    "img-src data:",
    "font-src data:",
    "connect-src 'none'",
    "base-uri 'none'",
    "form-action 'none'",
  ].join("; ");
  return html.replace(CHARSET, `${CHARSET}\n    <meta http-equiv="Content-Security-Policy" content="${policy}">`);
}
