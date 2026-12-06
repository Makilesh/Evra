/// <reference types="vitest/config" />
import { readFileSync } from "node:fs";
import path from "node:path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";
import { viteSingleFile } from "vite-plugin-singlefile";
import { withCsp } from "./csp.ts";

// The product name lives only in src/evra/constants.py (BUILD.md header). The build reads it from
// there: strings.ts says __APP_NAME__ (define), index.html says %APP_NAME% (the plugin below).
function readAppName(): string {
  const constants = readFileSync(path.resolve(import.meta.dirname, "../src/evra/constants.py"), "utf8");
  const name = /^APP_NAME = "([^"]+)"$/m.exec(constants)?.[1];
  if (!name) throw new Error('src/evra/constants.py has no APP_NAME = "…"');
  return name;
}

const APP_NAME = readAppName();

const pageTitle: Plugin = {
  name: "app-name-in-html",
  transformIndexHtml: (html) => html.replaceAll("%APP_NAME%", APP_NAME),
};

// The built page's policy goes in once singlefile has inlined everything (both run post, in order).
const contentSecurityPolicy: Plugin = {
  name: "content-security-policy",
  apply: "build",
  enforce: "post",
  generateBundle(_options, bundle) {
    const page = bundle["index.html"];
    if (page?.type !== "asset" || typeof page.source !== "string") throw new Error("no index.html to protect");
    page.source = withCsp(page.source);
  },
};

// The build is ONE self-contained index.html so pywebview can load it via file://
// without starting an HTTP server (BUILD.md §4.3, D6).
export default defineConfig({
  plugins: [react(), tailwindcss(), viteSingleFile(), contentSecurityPolicy, pageTitle],
  define: { __APP_NAME__: JSON.stringify(APP_NAME) },
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "./src") } },
  build: { outDir: "../src/evra/ui/web", emptyOutDir: true },
  server: { host: "127.0.0.1", port: 5173, strictPort: true },
  test: { environment: "jsdom", setupFiles: ["./src/test/setup.ts"] },
});
