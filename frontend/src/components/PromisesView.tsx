import { useRef } from "react";
import type { ItemStatus, OpenPromise } from "@/bridge";
import { NoModel } from "@/components/NoModel";
import { PromiseSections } from "@/components/PromiseSections";
import { SetAside } from "@/components/SetAside";
import { strings } from "@/strings";
import type { ShownPromises } from "@/usePeople";

interface PromisesViewProps {
  /** Null until Python has listed them. */
  promises: ShownPromises | null;
  /** Those set aside as not promises, the most recently set aside first; null until listed. */
  setAside: OpenPromise[] | null;
  /** Nothing is shown yet and the last read of them failed. */
  unread: boolean;
  onStatus: (id: string, status: ItemStatus) => void;
  /** Open a promise's meeting; at the transcript line it cites, when given. */
  onOpenMeeting: (meetingId: string, utteranceId?: string) => void;
  /** Open the chat a task was said in. */
  onOpenChat?: (chatId: string) => void;
  /** The tasks of the reminder just clicked: each offers to be reminded of again. */
  reminded?: string[];
  /** No AI model is set up: an empty page says why, with the way to set one up. */
  onSetUp?: () => void;
  now?: () => number;
}

// Every open promise across the 1:1s on the note's sheet, what you promised, then what they did,
// then those set aside, collapsed. It scrolls in its own scroller, as every page does (#root
// clips, RB65).
export function PromisesView({ promises, setAside, unread, onStatus, onOpenMeeting, onOpenChat, reminded, onSetUp, now = Date.now }: PromisesViewProps) {
  const heading = useRef<HTMLHeadingElement>(null);
  const empty = promises !== null && promises.you.length === 0 && promises.them.length === 0;
  const sheet = !empty || (setAside?.length ?? 0) > 0;
  return (
    <div className="enter h-full overflow-y-auto">
      <div className="measure-pad px-[var(--gutter)] pt-[30px] pb-12">
        <h1
          ref={heading}
          tabIndex={-1}
          className="font-display text-[clamp(2.25rem,4.6vw,3.75rem)] leading-[0.95] font-extrabold outline-none"
        >
          {strings.openPromises}
        </h1>
        {promises === null && unread && <p className="mt-6 max-w-[40rem] text-muted">{strings.promisesUnread}</p>}
        {empty &&
          (onSetUp ? (
            <NoModel text={strings.promisesNoModel} onSetUp={onSetUp} className="mt-6 max-w-[40rem]" />
          ) : (
            <p className="mt-6 max-w-[40rem] text-muted">{strings.noPromises}</p>
          ))}
        {promises && (
          <div className={sheet ? "sheet measure -mx-2.5 mt-4" : undefined}>
            <PromiseSections
              promises={promises}
              onStatus={onStatus}
              onOpenMeeting={onOpenMeeting}
              onOpenChat={onOpenChat}
              reminded={reminded}
              fallback={heading}
              now={now}
            />
            {setAside && (
              <SetAside rows={setAside} onStatus={onStatus} onOpenMeeting={onOpenMeeting} onOpenChat={onOpenChat} fallback={heading} now={now} />
            )}
          </div>
        )}
      </div>
    </div>
  );
}
