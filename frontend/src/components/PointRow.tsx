import type { Ref } from "react";
import type { Citation, ItemStatus, NoteBlock, Utterance } from "@/bridge";
import { CheckIcon } from "@/components/icons";
import { chatTime, formatClock } from "@/format";
import { cn } from "@/lib/utils";
import { strings } from "@/strings";

interface DoneBoxProps {
  checked: boolean;
  /** "Done: " and the task. */
  label: string;
  onChange: (checked: boolean) => void;
  ref?: Ref<HTMLInputElement>;
}

/** An action item's Done box, drawn like a time tab on its first line: ticked, it fills rule
 *  green. The label is positioned so the sr-only input stays in the row: a tick or Tab then
 *  scrolls the page's own scroller to the row, never the whole window (RB65). */
export function DoneBox({ checked, label, onChange, ref }: DoneBoxProps) {
  return (
    <label className="group relative flex h-[23px] flex-none cursor-pointer items-center">
      <input
        ref={ref}
        type="checkbox"
        className="peer sr-only"
        checked={checked}
        aria-label={label}
        onChange={(event) => onChange(event.target.checked)}
      />
      <span
        aria-hidden="true"
        className="inline-flex size-4 items-center justify-center rounded-sm border-[1.5px] border-rule/60 text-pad transition-colors group-hover:border-rule peer-checked:border-rule peer-checked:bg-rule peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-rule"
      >
        {checked && <CheckIcon width={12} height={12} strokeWidth={2} />}
      </span>
    </label>
  );
}

interface PointRowProps {
  block: NoteBlock;
  quotes: Utterance[];
  onCite: (id: string) => void;
  /** Given, an action item gets a Done box in its point cell. */
  onItemStatus?: (id: string, status: ItemStatus) => void;
  now?: () => number;
}

/** An action item names its owner first ("You: send …"), as its record says (RB41). */
function ownerOf(block: NoteBlock): { owner: string | null; rest: string } {
  const owner = block.item?.kind === "action_item" ? block.item.owner : null;
  if (owner && block.text.startsWith(`${owner}: `)) return { owner, rest: block.text.slice(owner.length + 2) };
  return { owner: null, rest: block.text };
}

// One point on the sheet: the point | its time tabs on the rule | the lines it came from, and
// the owner's own line when it came from their notes. Note points and answers share it.
export function PointRow({ block, quotes, onCite, onItemStatus, now = Date.now }: PointRowProps) {
  const { owner, rest } = ownerOf(block);
  const item = block.item?.kind === "action_item" ? block.item : undefined;
  const tick = item && onItemStatus ? (done: boolean) => onItemStatus(item.id, done ? "done" : "open") : undefined;
  const done = item?.status === "done";
  // One tab per time shown: two lines said in the same second (one each side) would read as two
  // identical tabs. It jumps to the earlier; the lines beside the point show both.
  const times = new Map<string, Citation>();
  for (const citation of block.citations) {
    const clock = formatClock(citation.start_ms);
    const shown = times.get(clock);
    if (!shown || citation.start_ms < shown.start_ms) times.set(clock, citation);
  }
  const point = owner ? (
    <>
      <b className="font-bold">{owner}:</b> {rest}
    </>
  ) : (
    rest
  );
  return (
    <li className="sheet-row point-row">
      {tick ? (
        <div className="sheet-point flex items-start gap-2.5">
          <DoneBox checked={done} label={strings.markDone(block.text)} onChange={tick} />
          <div className="min-w-0">
            <p className={cn(done && "text-muted line-through")}>{point}</p>
            {item?.remind_at && !done && (
              <p className="text-[13px] leading-5 text-muted tabular-nums">{strings.reminderAt(chatTime(item.remind_at, now()))}</p>
            )}
          </div>
        </div>
      ) : (
        <p className="sheet-point">{point}</p>
      )}
      <span className="sheet-mid on-rule">
        {[...times].map(([clock, citation]) => (
          <button key={clock} type="button" onClick={() => onCite(citation.utterance_id)} aria-label={strings.jumpTo(clock)} className="time-tab">
            {clock}
          </button>
        ))}
      </span>
      <div className="sheet-quotes">
        {quotes.map((line) => (
          <Quote key={line.id} line={line} />
        ))}
        {block.user_quote && (
          <p className="quote">
            <span className="caps mr-1.5 text-[14px] text-you">{strings.fromYourNotes}</span>
            <q>{block.user_quote.text}</q>
          </p>
        )}
      </div>
    </li>
  );
}

/** A transcript line on the sheet's far side: who said it, in their ink, then the words. */
export function Quote({ line }: { line: Utterance }) {
  return (
    <p className="quote">
      <span className={cn("caps mr-1.5 text-[14px]", line.channel === 0 ? "text-you" : "text-them")}>{line.speaker}</span>
      <q>{line.text}</q>
    </p>
  );
}
