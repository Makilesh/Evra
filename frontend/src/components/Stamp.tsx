import { strings } from "@/strings";

interface StampProps {
  model: string;
  points: number;
  /** Points the check removed; said only when there were some. */
  removed?: number;
}

// Provenance as one mark: where the note was written, by which model, how many points were checked
// and how many the check removed.
export function Stamp({ model, points, removed = 0 }: StampProps) {
  return (
    <div className="stamp">
      <p className="caps text-[15px] leading-4">{strings.writtenHere}</p>
      <p className="text-[13px] leading-4 font-medium">{model}</p>
      <p className="text-[13px] leading-4 font-medium">{strings.pointsChecked(points)}</p>
      {removed > 0 && <p className="text-[13px] leading-4 font-medium">{strings.pointsRemoved(removed, "lines")}</p>}
    </div>
  );
}
