import { strings } from "@/strings";

// No AI model is set up ("Set up later", "Transcripts only"): what can't happen without one, said
// before anything is typed, and the way to set one up.
export function NoModel({ text, onSetUp, className }: { text: string; onSetUp: () => void; className?: string }) {
  return (
    <div className={className}>
      <p className="text-muted">{text}</p>
      <button
        type="button"
        onClick={onSetUp}
        className="mt-3 rounded-lg bg-band px-3 py-1.5 font-semibold text-ink hover:bg-band-deep"
      >
        {strings.setUpAi}
      </button>
    </div>
  );
}
