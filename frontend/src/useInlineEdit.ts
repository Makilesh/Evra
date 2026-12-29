import { type ChangeEvent, type FocusEvent, type KeyboardEvent, useId, useLayoutEffect, useRef, useState } from "react";
import { strings } from "@/strings";

interface InlineEditOptions<R> {
  /** What the input starts from each time it opens. */
  initial: string;
  /** Saves the trimmed draft: null once saved, else why not. A save that throws reads as not
   *  saved. */
  save: (value: string) => Promise<R | null>;
  /** The caller's sentence for one of its refusals; null where it has none (then: not saved). */
  refusalText: (reason: R) => string | null;
  /** An empty draft is a save (who a 1:1 was with: no one); otherwise it asks for a name. */
  allowEmpty?: boolean;
  /** The focus moving to this element (null: out of the window) leaves the input open; for
   *  controls that belong to it. The caller closes it when the focus leaves them (`close`). */
  keepsOpen?: (next: Element | null) => boolean;
}

/** One in-place name editor: a button opens an input; Enter saves the trimmed draft and Escape
 *  cancels, either putting the focus back on the button; a blur closes it, unless the focus moves
 *  to something the caller says belongs to the input (`keepsOpen`). Every refusal says why
 *  under the input, which stays open (`aria-invalid`): the caller's words, else "type a name" for
 *  an empty one, else "couldn't save" (a refusal it has no words for, or a save that threw). A
 *  held Enter saves once and never opens the input again. */
export function useInlineEdit<R>({ initial, save, refusalText, allowEmpty = false, keepsOpen }: InlineEditOptions<R>) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(initial);
  const [refusal, setRefusal] = useState("");
  const button = useRef<HTMLButtonElement>(null); // opens the input, and gets the focus back
  const open = useRef(false); // the input, for a reply that lands after it closed
  const saving = useRef(false);
  const refocus = useRef(false);
  const refusalId = useId();

  // in the commit that closes the input, never a task later: a save's reply lands outside a
  // click, and its passive effect would leave the focus on the page in between
  useLayoutEffect(() => {
    if (editing || !refocus.current) return;
    refocus.current = false;
    button.current?.focus();
  }, [editing]);

  function begin() {
    open.current = true;
    setDraft(initial);
    setRefusal("");
    setEditing(true);
  }

  function end(focusButton: boolean) {
    open.current = false;
    refocus.current = focusButton;
    setRefusal("");
    setEditing(false);
  }

  async function commit() {
    if (saving.current) return;
    const value = draft.trim();
    if (!value && !allowEmpty) {
      setRefusal(strings.nameEmpty);
      return;
    }
    saving.current = true;
    let said: string | null = strings.nameNotSaved; // a save that throws is not saved
    try {
      const refused = await save(value);
      said = refused === null ? null : (refusalText(refused) ?? strings.nameNotSaved);
    } catch {
      // said below
    } finally {
      saving.current = false;
    }
    if (!open.current) return;
    if (said === null) end(true);
    else setRefusal(said);
  }

  // Spread onto the input; each caller adds its label, length and look.
  const input = {
    autoFocus: true,
    value: draft,
    "aria-invalid": refusal ? true : undefined,
    "aria-describedby": refusal ? refusalId : undefined,
    onChange: (event: ChangeEvent<HTMLInputElement>) => {
      setDraft(event.target.value);
      setRefusal("");
    },
    onKeyDown: (event: KeyboardEvent<HTMLInputElement>) => {
      if (event.key === "Enter") {
        event.preventDefault(); // no keypress: it would press the button the focus returns to
        if (!event.repeat) void commit(); // a held Enter saves once
      }
      if (event.key === "Escape") {
        event.preventDefault(); // it has done its work: a talk's Esc leaves it be
        end(true);
      }
    },
    onBlur: (event: FocusEvent<HTMLInputElement>) => {
      if (open.current && !keepsOpen?.(event.relatedTarget)) end(false);
    },
  };
  // Spread onto the button that opens the input (it gets the focus back). A held Enter's repeats
  // land on it once a save returns the focus: they must not open the input again.
  const opener = {
    ref: button,
    onClick: begin,
    onKeyDown: (event: KeyboardEvent<HTMLButtonElement>) => {
      if (event.repeat) event.preventDefault();
    },
  };
  // Closes it, as a blur does or (`focusButton`) as Escape does; nothing when it is closed.
  function close(focusButton = false) {
    if (open.current) end(focusButton);
  }
  // Starts the draft over from `value`, with no refusal showing.
  function reset(value: string) {
    setDraft(value);
    setRefusal("");
  }
  return { editing, refusal, refusalId, opener, input, close, reset };
}
