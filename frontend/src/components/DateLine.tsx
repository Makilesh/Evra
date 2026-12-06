import { useEffect, useId, useRef, useState } from "react";
import type { MeetingSummary, Person } from "@/bridge";
import { InlineRefusal, MAX_NAME } from "@/components/InlineEdit";
import { meetingLine } from "@/format";
import { strings } from "@/strings";
import { useInlineEdit } from "@/useInlineEdit";
import type { RenameRefusal, WithRefusal } from "@/usePeople";

interface DateLineProps {
  meeting: MeetingSummary;
  person: Person | null;
  people: Person[];
  onSetPerson: (name: string) => Promise<WithRefusal | null>;
  onRenamePerson: (personId: string, name: string) => Promise<RenameRefusal | null>;
  onRemovePerson: (personId: string) => Promise<boolean>;
  /** The clock the date reads its year against. */
  now: () => number;
}

const QUIET_BUTTON =
  "rounded-sm text-[13px] leading-5 text-muted underline decoration-transparent underline-offset-[3px] hover:text-ink hover:decoration-rule";

// The day, time and length, then who the 1:1 was with. The name is a quiet button; it opens an
// input on the band, as the title does, suggesting everyone named so far (`useInlineEdit`): Enter
// saves (an empty name says no one), Escape cancels, and either puts the focus back on the button.
// With a person linked, two quiet buttons sit under the open input: one renames them everywhere
// (the input then changes their name, Escape going back to the "with" input) and one removes them
// from all meetings, asking first. The focus moving between the input and these keeps it open.
export function DateLine({ meeting, person, people, onSetPerson, onRenamePerson, onRemovePerson, now }: DateLineProps) {
  const [renaming, setRenaming] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [removeFailed, setRemoveFailed] = useState(false);
  const block = useRef<HTMLDivElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const renameButton = useRef<HTMLButtonElement>(null);
  const removeButton = useRef<HTMLButtonElement>(null);
  const keep = useRef<HTMLButtonElement>(null);
  const removing = useRef(false);
  const { editing, refusal, refusalId, opener, input, close, reset } = useInlineEdit<WithRefusal | RenameRefusal>({
    initial: person?.name ?? "",
    save: (value) => (renaming && person ? onRenamePerson(person.id, value) : onSetPerson(value)),
    refusalText: (reason) => {
      if (reason === "reserved") return strings.nameReserved;
      if (!renaming) return null;
      return reason === "taken" ? strings.nameTaken : reason === "invalid" ? strings.nameEmpty : null;
    },
    allowEmpty: !renaming,
    keepsOpen: (next) => next !== null && block.current?.contains(next) === true,
  });
  const listId = useId();
  const day = meetingLine(meeting, now());
  const lead = strings.withPerson(""); // the words before the name

  useEffect(() => {
    if (confirming) keep.current?.focus(); // the safe choice
  }, [confirming]);

  function startRename(name: string) {
    setRenaming(true);
    reset(name);
    field.current?.focus();
  }

  function stopRename(name: string) {
    setRenaming(false);
    reset(name);
    renameButton.current?.focus();
  }

  function cancelRemove() {
    setConfirming(false);
    removeButton.current?.focus();
  }

  async function remove(personId: string) {
    if (removing.current) return;
    removing.current = true;
    let done = false;
    try {
      done = await onRemovePerson(personId);
    } catch {
      // not removed: said below
    } finally {
      removing.current = false;
    }
    if (done) {
      close(true);
      return;
    }
    setConfirming(false);
    setRemoveFailed(true);
    removeButton.current?.focus();
  }

  return (
    <div
      ref={block}
      onBlur={(event) => {
        if (editing && !block.current?.contains(event.relatedTarget)) close();
      }}
    >
      <p className="mt-2 text-[13px] leading-5 text-muted tabular-nums">
        {editing ? (
          <>
            <span>{day}</span>
            {" · "}
            {lead}
            <input
              ref={field}
              aria-label={strings.withLabel}
              autoComplete="off"
              spellCheck={false}
              list={renaming ? undefined : listId}
              maxLength={MAX_NAME}
              {...input}
              onKeyDown={(event) => {
                if (event.key === "Escape" && renaming && person) {
                  event.preventDefault();
                  stopRename(person.name);
                } else input.onKeyDown(event);
              }}
              className="ml-0.5 w-56 max-w-full rounded-md bg-band px-1.5 font-semibold text-ink"
            />
            <datalist id={listId}>
              {people.map((p) => (
                <option key={p.id} value={p.name} />
              ))}
            </datalist>
          </>
        ) : (
          <>
            <span>{person ? day : `${day} · ${strings.oneOnOne}`}</span>
            {" · "}
            {person && <span aria-hidden="true">{lead}</span>}
            <button
              type="button"
              aria-label={person ? strings.withPerson(person.name) : undefined}
              {...opener}
              onClick={() => {
                setRenaming(false);
                setConfirming(false);
                setRemoveFailed(false);
                opener.onClick();
              }}
              className="ml-0.5 rounded-md font-semibold text-ink underline decoration-rule underline-offset-[3px] hover:decoration-2"
            >
              {person ? person.name : strings.addWith}
            </button>
          </>
        )}
      </p>
      <InlineRefusal refusal={refusal} id={refusalId} />
      {editing && person && (
        <>
          <div className="mt-1 flex flex-wrap gap-x-4">
            <button ref={renameButton} type="button" onClick={() => startRename(person.name)} className={QUIET_BUTTON}>
              {strings.renameEverywhere(person.name)}
            </button>
            <button
              ref={removeButton}
              type="button"
              aria-expanded={confirming}
              onClick={() => {
                setRemoveFailed(false);
                setConfirming(true);
              }}
              className={QUIET_BUTTON}
            >
              {strings.removeFromAll(person.name)}
            </button>
          </div>
          {confirming && (
            <div
              role="group"
              aria-label={strings.removeFromAll(person.name)}
              onKeyDown={(event) => {
                if (event.key === "Escape") {
                  event.stopPropagation();
                  cancelRemove();
                }
              }}
              className="mt-2 max-w-[40rem] rounded-[10px] bg-band-deep px-4 py-3"
            >
              <p className="font-semibold text-ink">{strings.removeConfirm(person.name)}</p>
              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => void remove(person.id)}
                  className="rounded-lg bg-ink px-4 py-2 font-semibold text-pad transition-colors hover:bg-ink/88"
                >
                  {strings.removeYes}
                </button>
                <button
                  ref={keep}
                  type="button"
                  onClick={cancelRemove}
                  className="rounded-lg bg-pad px-4 py-2 font-semibold text-ink transition-colors hover:bg-band"
                >
                  {strings.removeNo}
                </button>
              </div>
            </div>
          )}
          {removeFailed && (
            <p role="alert" className="mt-1 text-[13px] leading-5 text-muted">
              {strings.removeFailed}
            </p>
          )}
        </>
      )}
    </div>
  );
}
