// A General answer as React elements, by Evra's own subset of Markdown (DESIGN.md, Assistant):
// paragraphs, # to ### lines, bold, italic and code, fenced code with its own Copy, lists one
// level deep, quotes, pipe tables and rules. Nothing in the text is ever live: HTML shows as text,
// a link as its words and its address, an image as its alt text. Every node is built here, never
// from the text's HTML. A fence still open (the answer is streaming) is code to the end.
import { Fragment, useEffect, useMemo, useState, type ReactNode } from "react";
import { copyText } from "@/clipboard";
import { AlertIcon, CheckIcon, CopyIcon } from "@/components/icons";
import { strings } from "@/strings";

type Align = "left" | "center" | "right" | null;
type ListBlock = { kind: "list"; ordered: boolean; start: number; items: Block[][] };
type TableBlock = { kind: "table"; align: Align[]; head: string[]; rows: string[][] };
type Block =
  | { kind: "paragraph"; text: string }
  | { kind: "heading"; level: number; text: string }
  | { kind: "rule" }
  | { kind: "code"; code: string }
  | { kind: "quote"; blocks: Block[] }
  | ListBlock
  | TableBlock;

// A backtick fence has no backtick after it on its line (that is inline code).
const FENCE = /^( {0,3})(`{3,}(?=[^`]*$)|~{3,})/;
const HEADING = /^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$/;
const RULE = /^ {0,3}(?:(?:-[ \t]*){3,}|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,})$/;
const QUOTE = /^ {0,3}> ?(.*)$/;
const ITEM = /^( *)([-*+]|(\d{1,9})[.)])( +|$)(.*)$/;
const DELIMITER_CELL = /^:?-+:?$/;
const WORD = /[\p{L}\p{N}]/u;
const SPACE = /\s/;
const PUNCTUATION = /[!-/:-@[-`{-~]/;
/** Lists nest one level: a list's items at `level` 0 may hold a list, whose items are level 1. */
const DEEPEST = 1;
/** The code face (DESIGN.md Typography): the system monospace, the one face not bundled. */
const CODE_FACE = "[font-family:ui-monospace,'Cascadia_Mono',Consolas,monospace] text-[13px] leading-5";

export function Markdown({ text }: { text: string }) {
  const blocks = useMemo(() => parseBlocks(linesOf(text), 0), [text]);
  return <div className="flex flex-col gap-2 [overflow-wrap:anywhere]">{blocks.map(blockView)}</div>;
}

// --- blocks ------------------------------------------------------------------------------------

function linesOf(text: string): string[] {
  return text
    .replace(/\r\n?/g, "\n")
    .split("\n")
    .map((line) => line.replace(/^[ \t]+/, (lead) => lead.replace(/\t/g, "    ")));
}

const blank = (line: string) => line.trim() === "";
const indentOf = (line: string) => line.length - line.replace(/^ +/, "").length;
const unindented = (line: string, width: number) => line.slice(Math.min(width, indentOf(line)));

/** A fence's closing line: the same character, at least as many. */
function closes(line: string, fence: string): boolean {
  const mark = line.trim();
  return indentOf(line) <= 3 && mark.length >= fence.length && mark === fence[0].repeat(mark.length);
}

interface Marker {
  indent: number;
  ordered: boolean;
  start: number;
  /** Where the item's own lines start. */
  width: number;
  content: string;
}

function markerOf(line: string): Marker | null {
  const found = ITEM.exec(line);
  if (!found || RULE.test(line)) return null;
  const [, lead, mark, digits, gap, content] = found;
  const width = lead.length + mark.length + (gap.length >= 1 && gap.length <= 4 ? gap.length : 1);
  return { indent: lead.length, ordered: digits !== undefined, start: digits ? Number(digits) : 1, width, content };
}

function cells(line: string): string[] {
  let row = line.trim();
  if (row.startsWith("|")) row = row.slice(1);
  if (row.endsWith("|") && !row.endsWith("\\|")) row = row.slice(0, -1);
  return row.split(/(?<!\\)\|/).map((cell) => cell.trim().replace(/\\\|/g, "|"));
}

/** A header row with a delimiter row under it, cell for cell (GFM). */
function tableAt(lines: string[], i: number): boolean {
  const next = lines[i + 1];
  if (!lines[i].includes("|") || next === undefined || !next.includes("|")) return false;
  const delimiter = cells(next);
  return delimiter.every((cell) => DELIMITER_CELL.test(cell)) && delimiter.length === cells(lines[i]).length;
}

function alignOf(cell: string): Align {
  if (cell.startsWith(":")) return cell.endsWith(":") ? "center" : "left";
  return cell.endsWith(":") ? "right" : null;
}

/** A fence, a heading, a rule or a quote starts on this line. */
const opensBlock = (line: string) => FENCE.test(line) || HEADING.test(line) || RULE.test(line) || QUOTE.test(line);

/** A line that ends a paragraph: another block starts there. A list item does where lists may
 *  start, unless it is empty or numbered from other than 1 ("2024. A good year" goes on). */
function interrupts(lines: string[], i: number, level: number): boolean {
  if (opensBlock(lines[i]) || tableAt(lines, i)) return true;
  const marker = level <= DEEPEST ? markerOf(lines[i]) : null;
  return marker !== null && marker.content.trim() !== "" && (!marker.ordered || marker.start === 1);
}

function parseBlocks(lines: string[], level: number): Block[] {
  const blocks: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const fence = FENCE.exec(line);
    const heading = HEADING.exec(line);
    if (blank(line)) {
      i++;
    } else if (fence) {
      const code: string[] = [];
      for (i++; i < lines.length && !closes(lines[i], fence[2]); i++) code.push(unindented(lines[i], fence[1].length));
      blocks.push({ kind: "code", code: code.join("\n") });
      i++; // past the closing line; an open fence ran to the end
    } else if (heading) {
      if (heading[2]) blocks.push({ kind: "heading", level: heading[1].length, text: heading[2] });
      i++;
    } else if (RULE.test(line)) {
      blocks.push({ kind: "rule" });
      i++;
    } else if (QUOTE.test(line)) {
      const quoted: string[] = [];
      for (let q = QUOTE.exec(lines[i]); q; q = QUOTE.exec(lines[++i] ?? "")) quoted.push(q[1]);
      blocks.push({ kind: "quote", blocks: parseBlocks(quoted, level) });
    } else if (level <= DEEPEST && markerOf(line)) {
      i = parseList(lines, i, level, blocks);
    } else if (tableAt(lines, i)) {
      i = parseTable(lines, i, blocks);
    } else {
      const text = [line.trim()];
      for (i++; i < lines.length && !blank(lines[i]) && !interrupts(lines, i, level); i++) text.push(lines[i].trim());
      blocks.push({ kind: "paragraph", text: text.join("\n") });
    }
  }
  return blocks;
}

/** A list from line `start`; returns the line after it. At the deepest level every item marker
 *  starts a sibling, so a list nested deeper joins the nested one. */
function parseList(lines: string[], start: number, level: number, blocks: Block[]): number {
  const first = markerOf(lines[start]) as Marker;
  const items: string[][] = [];
  let item: string[] = [];
  let width = first.width;
  let fence: string | null = null; // a fence open in the item: every line is the item's
  let afterBlank = false;
  let i = start;
  const own = (content: string) => {
    item.push(content);
    fence = FENCE.exec(content)?.[2] ?? null;
    afterBlank = false;
  };
  for (; i < lines.length; i++) {
    const line = lines[i];
    if (fence !== null) {
      const content = unindented(line, width);
      item.push(content);
      if (closes(content, fence)) fence = null;
      continue;
    }
    if (blank(line)) {
      item.push("");
      afterBlank = true;
      continue;
    }
    const marker = markerOf(line);
    if (marker && (level === DEEPEST || marker.indent < width)) {
      if (i > start && level < DEEPEST && marker.ordered !== first.ordered) break; // another list
      if (i > start) items.push(item);
      item = [];
      width = marker.width;
      own(marker.content);
    } else if (indentOf(line) >= width) {
      own(line.slice(width));
    } else if (!afterBlank && !opensBlock(line)) {
      item.push(line.trim()); // the item's paragraph goes on
    } else {
      break;
    }
  }
  items.push(item);
  const parsed = items.map((own) => parseBlocks(own, level + 1));
  blocks.push({ kind: "list", ordered: first.ordered, start: first.start, items: parsed });
  return i;
}

function parseTable(lines: string[], start: number, blocks: Block[]): number {
  const head = cells(lines[start]);
  const align = cells(lines[start + 1]).map(alignOf);
  const rows: string[][] = [];
  let i = start + 2;
  for (; i < lines.length && !blank(lines[i]) && lines[i].includes("|"); i++) {
    const row = cells(lines[i]);
    rows.push(head.map((_, n) => row[n] ?? ""));
  }
  blocks.push({ kind: "table", align, head, rows });
  return i;
}

// --- drawing -----------------------------------------------------------------------------------

const HEADINGS = ["h3", "h4", "h5"] as const;
const ALIGNED = { left: "text-left", center: "text-center", right: "text-right" } as const;

function blockView(block: Block, key: number): ReactNode {
  switch (block.kind) {
    case "paragraph":
      return <p key={key}>{inline(block.text)}</p>;
    case "heading": {
      const Heading = HEADINGS[Math.min(block.level, HEADINGS.length) - 1];
      return (
        <Heading key={key} className="font-semibold">
          {inline(block.text)}
        </Heading>
      );
    }
    case "rule":
      return <hr key={key} className="border-band-deep" />;
    case "code":
      return <CodeBlock key={key} code={block.code} />;
    case "quote":
      return (
        <blockquote key={key} className="flex flex-col gap-2 pl-4 text-muted">
          {block.blocks.map(blockView)}
        </blockquote>
      );
    case "list":
      return <ListView key={key} list={block} />;
    case "table":
      return <TableView key={key} table={block} />;
  }
}

function ListView({ list }: { list: ListBlock }) {
  const items = list.items.map((blocks, n) => (
    <li key={n} className="space-y-1">
      {blocks.map(blockView)}
    </li>
  ));
  return list.ordered ? (
    <ol
      start={list.start === 1 ? undefined : list.start}
      className="list-decimal pl-[22px] marker:text-muted marker:tabular-nums"
    >
      {items}
    </ol>
  ) : (
    <ul className="list-disc pl-[22px] marker:text-muted">{items}</ul>
  );
}

function TableView({ table }: { table: TableBlock }) {
  const aligned = (n: number) => ALIGNED[table.align[n] ?? "left"];
  return (
    <div className="overflow-x-auto">
      <table className="border-collapse [overflow-wrap:normal]">
        <thead>
          <tr>
            {table.head.map((cell, n) => (
              <th key={n} className={`caps px-3 pb-1.5 align-bottom text-[13px] leading-4 text-muted first:pl-0 ${aligned(n)}`}>
                {inline(cell)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((row, r) => (
            <tr key={r} className="border-t border-band-deep">
              {row.map((cell, n) => (
                <td key={n} className={`px-3 py-1.5 align-top first:pl-0 ${aligned(n)}`}>
                  {inline(cell)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** A code well with a quiet Copy at its top right; Copied (or why not) shows for 2 seconds. */
function CodeBlock({ code }: { code: string }) {
  const [result, setResult] = useState<"idle" | "copied" | "failed">("idle");
  useEffect(() => {
    if (result === "idle") return;
    const timer = window.setTimeout(() => setResult("idle"), 2000);
    return () => window.clearTimeout(timer);
  }, [result]);

  async function copy() {
    setResult((await copyText(code)) ? "copied" : "failed");
  }

  return (
    <div className="relative rounded-[10px] bg-band">
      <pre className={`overflow-x-auto py-2.5 pr-24 pl-3 ${CODE_FACE}`}>
        <code>{code}</code>
      </pre>
      <button
        type="button"
        onClick={() => void copy()}
        className="absolute top-1 right-1 inline-flex h-8 items-center gap-1.5 rounded-lg px-1.5 text-[13px] leading-5 font-semibold text-muted transition-colors hover:bg-band-deep hover:text-ink"
      >
        {result === "copied" ? <CheckIcon /> : result === "failed" ? <AlertIcon /> : <CopyIcon />}
        <span aria-live="polite">
          {result === "copied" ? strings.copied : result === "failed" ? strings.copyFailed : strings.copy}
        </span>
      </button>
    </div>
  );
}

// --- inline ------------------------------------------------------------------------------------

/** How many `char` in a row from `i`. */
function runAt(text: string, i: number, char: string): number {
  let j = i;
  while (text[j] === char) j++;
  return j - i;
}

/** Where a run of exactly `size` backticks starts, from `from`; -1 for none. */
function closingTicks(text: string, from: number, size: number): number {
  for (let j = text.indexOf("`", from); j >= 0; j = text.indexOf("`", j)) {
    const run = runAt(text, j, "`");
    if (run === size) return j;
    j += run;
  }
  return -1;
}

/** `*em*`, `_em_`, `**strong**`, `__strong__` or `***both***` from `i`: the text inside and
 *  where it ends. An underscore inside a word (snake_case) opens and closes nothing. */
function emphasisAt(text: string, i: number): { inner: string; size: number; end: number } | null {
  const char = text[i];
  const size = runAt(text, i, char);
  if (size > 3 || SPACE.test(text[i + size] ?? " ")) return null;
  if (char === "_" && WORD.test(text[i - 1] ?? "")) return null;
  for (let j = i + size + 1; j < text.length; j++) {
    if (text[j] !== char) continue;
    const run = runAt(text, j, char);
    const closer = run === size && !SPACE.test(text[j - 1]) && !(char === "_" && WORD.test(text[j + run] ?? ""));
    if (closer) return { inner: text.slice(i + size, j), size, end: j + run };
    j += run - 1;
  }
  return null;
}

interface Link {
  label: string;
  url: string;
  end: number;
}

/** `[label](url "title")` from `i`, the title dropped; null when it isn't one. */
function linkAt(text: string, i: number): Link | null {
  let j = i;
  for (let depth = 0; j < text.length; j++) {
    if (text[j] === "\\") j++;
    else if (text[j] === "[") depth++;
    else if (text[j] === "]" && --depth === 0) break;
  }
  if (text[j] !== "]" || text[j + 1] !== "(") return null;
  let k = j + 2;
  for (let depth = 1; k < text.length; k++) {
    if (text[k] === "\\") k++;
    else if (text[k] === "\n") return null;
    else if (text[k] === "(") depth++;
    else if (text[k] === ")" && --depth === 0) break;
  }
  if (text[k] !== ")") return null;
  const target = text.slice(j + 2, k).trim();
  const close = target.indexOf(">");
  const url = target.startsWith("<") ? target.slice(1, close < 0 ? undefined : close) : target.split(/\s+/)[0];
  return { label: text.slice(i + 1, j), url, end: k + 1 };
}

/** A link's words, then its address in muted ink: never a live link. */
function linkView(link: Link, key: number): ReactNode {
  const label = link.label.trim();
  if (!link.url || label === link.url) return label || link.url;
  return (
    <Fragment key={key}>
      {inline(link.label)} <span className="text-muted">({link.url})</span>
    </Fragment>
  );
}

/** Inline code drops one space each side when it has both (CommonMark). */
function codeText(raw: string): string {
  const code = raw.replace(/\n/g, " ");
  return code.length > 2 && code.startsWith(" ") && code.endsWith(" ") && code.trim() ? code.slice(1, -1) : code;
}

function inline(text: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  let plain = ""; // text since the last element; a line break in it is a <br>
  const flush = () => {
    plain.split("\n").forEach((part, n) => {
      if (n > 0) nodes.push(<br key={nodes.length} />);
      if (part) nodes.push(part);
    });
    plain = "";
  };
  const add = (node: (key: number) => ReactNode) => {
    flush();
    nodes.push(node(nodes.length));
  };
  let i = 0;
  while (i < text.length) {
    const char = text[i];
    if (char === "\\" && PUNCTUATION.test(text[i + 1] ?? "")) {
      plain += text[i + 1];
      i += 2;
      continue;
    }
    if (char === "`") {
      const size = runAt(text, i, "`");
      const end = closingTicks(text, i + size, size);
      if (end >= 0) {
        const code = codeText(text.slice(i + size, end));
        add((key) => (
          <code key={key} className={`rounded-[4px] bg-band px-1 py-px ${CODE_FACE}`}>
            {code}
          </code>
        ));
        i = end + size;
      } else {
        plain += text.slice(i, i + size);
        i += size;
      }
      continue;
    }
    const image = char === "!" && text[i + 1] === "[" ? linkAt(text, i + 1) : null;
    if (image) {
      plain += image.label; // its alt text
      i = image.end;
      continue;
    }
    const link = char === "[" ? linkAt(text, i) : null;
    if (link) {
      add((key) => linkView(link, key));
      i = link.end;
      continue;
    }
    if (char === "*" || char === "_") {
      const emphasis = emphasisAt(text, i);
      if (emphasis) {
        const inner = inline(emphasis.inner);
        add((key) =>
          emphasis.size === 1 ? (
            <em key={key}>{inner}</em>
          ) : (
            <strong key={key} className="font-semibold">
              {emphasis.size === 3 ? <em>{inner}</em> : inner}
            </strong>
          ),
        );
        i = emphasis.end;
      } else {
        const size = runAt(text, i, char);
        plain += text.slice(i, i + size);
        i += size;
      }
      continue;
    }
    plain += char;
    i++;
  }
  flush();
  return nodes;
}
