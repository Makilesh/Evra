import { useId, useState, type FormEvent } from "react";
import { getApi, type ChatTask } from "@/bridge";
import { Line, META } from "@/components/ListRows";
import { chatTime, dueWhen } from "@/format";
import { cn } from "@/lib/utils";
import { strings } from "@/strings";

const LINK = "rounded-sm font-semibold text-ink underline decoration-rule underline-offset-[3px] hover:decoration-2";

/** The tasks a turn saved, changed or set aside, under its answer: each can be undone at once, and
 *  its reminder moved. Python says the chat changed after either, so the rows are read again. */
export function TaskRows({ tasks, now }: { tasks: ChatTask[]; now: () => number }) {
  return tasks.map((task) => <TaskRow key={task.id} task={task} now={now} />);
}

function TaskRow({ task, now }: { task: ChatTask; now: () => number }) {
  const id = useId();
  const [changing, setChanging] = useState(false);
  const [words, setWords] = useState("");
  const [refusal, setRefusal] = useState<string | null>(null);
  const open = task.status === "open";
  // once ticked or set aside on Promises, its own Undo there is the one that counts
  const undoes = open || (task.status === "dismissed" && task.changed);
  const asking = open && (task.ask || changing);
  const said = task.status === "done" ? strings.done : !open ? strings.setAside : task.changed ? strings.taskChanged : strings.taskAdded;
  const due = dueWhen(task, now());
  const facts = [
    due && strings.taskDue(due),
    open && task.remind_at !== null && strings.reminderAt(chatTime(task.remind_at, now())),
    task.chat_id === null && strings.taskOutsideChat,
  ].filter(Boolean);

  async function undo() {
    setRefusal(null);
    const ok = await getApi()
      .then((api) => api.undo_task(task.id))
      .then((reply) => reply.ok, () => false);
    if (!ok) setRefusal(strings.taskNotChanged);
  }

  async function remind(event: FormEvent) {
    event.preventDefault();
    if (!words.trim()) return;
    const reply = await getApi()
      .then((api) => api.remind_of_task(task.id, words.trim()))
      .catch(() => ({ ok: false, reason: "failed" }));
    if (!reply.ok) return setRefusal(reply.reason === "unreadable" ? strings.timeUnreadable : strings.taskNotChanged);
    setRefusal(null);
    setWords("");
    setChanging(false);
  }

  return (
    <Line className="pt-2 pb-0.5">
      <p>
        <span className="text-[13px] leading-5 font-semibold text-rule-ink">{said}</span> {task.text}
      </p>
      <p className={META}>
        {facts.join(" · ")}
        {facts.length > 0 && undoes && " · "}
        {open && !asking && (
          <>
            <button type="button" aria-label={strings.changeReminder(task.text)} onClick={() => setChanging(true)} className={LINK}>
              {strings.change}
            </button>
            {" · "}
          </>
        )}
        {undoes && (
          <button type="button" aria-label={strings.undoTask(task.text)} onClick={() => void undo()} className={LINK}>
            {strings.undo}
          </button>
        )}
      </p>
      {asking && (
        <form onSubmit={(event) => void remind(event)} className="flex flex-wrap items-center gap-2 pt-1 text-[13px] leading-5">
          <label htmlFor={id}>{strings.whenToRemind}</label>
          <input
            id={id}
            autoFocus={changing}
            value={words}
            maxLength={200}
            placeholder={strings.whenExample}
            onChange={(event) => setWords(event.target.value)}
            onKeyDown={(event) => event.key === "Escape" && setChanging(false)}
            className="w-36 rounded-lg bg-band px-2 py-1"
          />
          <button type="submit" className={cn(LINK, "px-0.5")}>
            {strings.setReminder}
          </button>
        </form>
      )}
      <p role="status" className={META}>
        {refusal}
      </p>
    </Line>
  );
}
