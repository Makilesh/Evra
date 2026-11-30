// A record's ticks (RB41): a tick (or untick) shows at once; one record's ticks are saved one after
// another, and once the last is answered the box shows what Python last confirmed, so quick ticks
// leave the window and the database agreeing. useEvra keeps one queue for the open note and the
// Promises page together.
import { useCallback, useRef } from "react";
import { getApi, type ItemStatus, type MeetingDetail, type NoteItem } from "@/bridge";

/** The open note's record with this id, in whichever section it is. */
export function noteItem(detail: MeetingDetail | null, id: string): NoteItem | undefined {
  for (const section of detail?.note?.sections ?? []) {
    for (const block of section.blocks) {
      if (block.item?.id === id) return block.item;
    }
  }
  return undefined;
}

/** The meeting with one record's status changed; as it was when the record is not in its note. */
export function withItemStatus(detail: MeetingDetail | null, id: string, status: ItemStatus): MeetingDetail | null {
  const note = detail?.note;
  if (!detail || !note || !noteItem(detail, id)) return detail;
  const sections = note.sections.map((section) => ({
    ...section,
    blocks: section.blocks.map((block) =>
      block.item?.id === id ? { ...block, item: { ...block.item, status } } : block,
    ),
  }));
  return { ...detail, note: { ...note, sections } };
}

/** One record's ticks: saved one after another, with the status Python last confirmed. */
interface Ticks {
  saves: Promise<void>;
  confirmed: ItemStatus;
  waiting: number;
}

/** The one way a record's status changes. `statusOf` gives the status shown now (undefined: the
 *  record isn't shown). `show` shows a status: at once (`saved` false), then, once the last tick
 *  is answered, the one Python confirmed (`saved` true). The returned function is true when this
 *  tick was saved. */
export function useItemStatus(
  statusOf: (id: string) => ItemStatus | undefined,
  show: (id: string, status: ItemStatus, saved: boolean) => void,
): (id: string, status: ItemStatus) => Promise<boolean> {
  const ticks = useRef(new Map<string, Ticks>());
  return useCallback(
    async (id: string, status: ItemStatus): Promise<boolean> => {
      const current = statusOf(id);
      if (current === undefined) return false;
      const tick = ticks.current.get(id) ?? { saves: Promise.resolve(), confirmed: current, waiting: 0 };
      ticks.current.set(id, tick);
      tick.waiting += 1;
      show(id, status, false);
      let ok = false;
      tick.saves = tick.saves.then(async () => {
        try {
          ok = (await (await getApi()).set_item_status(id, status)).ok;
        } catch {
          // not saved: the box goes back below
        }
        if (ok) tick.confirmed = status;
      });
      await tick.saves;
      tick.waiting -= 1;
      if (tick.waiting === 0) {
        // the next run of ticks starts from the status shown then, which a reload may have changed
        ticks.current.delete(id);
        show(id, tick.confirmed, true);
      }
      return ok;
    },
    [statusOf, show],
  );
}
