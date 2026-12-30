import { useId, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { AskFailureReason, ChatMessage } from "@/bridge";
import { AnswerRows, type AnswerActions } from "@/components/AnswerRows";
import { DownIcon } from "@/components/icons";
import { cn } from "@/lib/utils";
import { askFailureText, strings } from "@/strings";
import { isFinal } from "@/useAssistant";

interface AssistantThreadProps {
  messages: ChatMessage[];
  /** The chat shown; null for a new one. Another chat opens at its foot. */
  chatId: string | null;
  /** At the foot of an empty thread: the starters. */
  empty: ReactNode;
  answers: AnswerActions;
  /** What a talk has to say (its state, or how it ended), read out before all else; null for none. */
  talkSays?: string | null;
  /** Jump to latest was pressed: the focus goes on to the box. */
  onJumped: () => void;
}

/** Within this of the foot, the view follows the answer as it grows (as the transcript does). */
const NEAR_FOOT_PX = 40;

interface Pair {
  question: ChatMessage | null;
  answer: ChatMessage | null;
}

/** Each question with the answer after it. */
function paired(messages: ChatMessage[]): Pair[] {
  const pairs: Pair[] = [];
  for (const message of messages) {
    const last = pairs.at(-1);
    if (message.role === "assistant" && last?.question && last.answer === null) last.answer = message;
    else pairs.push(message.role === "user" ? { question: message, answer: null } : { question: null, answer: message });
  }
  return pairs;
}

/** The answers being written. */
const liveIds = (messages: ChatMessage[]) => messages.filter((m) => m.role === "assistant" && !isFinal(m)).map((m) => m.id);

/** How an answer ended, read out as it lands; nothing for one that was said aloud. */
function outcome(m: ChatMessage): string {
  if (m.state === "failed") return askFailureText((m.reason ?? undefined) as AskFailureReason | undefined);
  if (m.state === "stopped") return m.reason === "recording" ? strings.stoppedRecording : strings.stopped;
  if (m.state === "cut") return strings.talkCut;
  if (m.state === "skipped") return strings.talkSkipped;
  return m.spoken ? "" : strings.answerReady;
}

// The chat's questions and answers on the note sheet, between the head and the box. It fades in
// over its first 12px and out over its last 28px. It follows its foot while the view is there;
// scrolled up, Jump to latest sits on the rule. A screen reader hears that an answer is being
// written and when it lands, never its words as they arrive.
export function AssistantThread({ messages, chatId, empty, answers, talkSays = null, onJumped }: AssistantThreadProps) {
  const box = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  const [offFoot, setOffFoot] = useState(false);
  const pairs = useMemo(() => paired(messages), [messages]);
  const last = messages.at(-1);
  const lastGeneral = last?.role === "assistant" && last.mode === "general" && !answers.talking ? last.id : null;

  const live = liveIds(messages);
  const liveKey = live.join(" ");
  const [heard, setHeard] = useState({ key: liveKey, ids: live });
  // The latest of the answers' news and the talk's word, each said once: both when they come together.
  const [says, setSays] = useState({ talk: talkSays, text: talkSays ?? "" });
  let news: string | null = null;
  if (heard.key !== liveKey) {
    setHeard({ key: liveKey, ids: live });
    const ended = heard.ids.map((id) => messages.find((m) => m.id === id)).find((m) => m !== undefined && isFinal(m));
    if (ended) news = outcome(ended);
    else if (live.some((id) => !heard.ids.includes(id))) {
      news = messages.some((m) => m.spoken && live.includes(m.id)) ? "" : strings.writing;
    }
  }
  const talkSaid = talkSays !== says.talk;
  if (talkSaid || (news !== null && (news || talkSays === null))) {
    const parts = [news, talkSaid ? talkSays : null].filter((part) => part);
    setSays({ talk: talkSays, text: parts.map((part, n) => (n < parts.length - 1 ? part?.replace(/\.$/, "") : part)).join(". ") });
  }

  // To the foot as the answer grows, as a talk's strip takes the box's place, and for a new question or another chat. A My meetings answer
  // arrives whole: one taller than the view lands with its question at the top of the view instead
  // (a General answer was followed as it streamed, so the view stays with its end).
  const seen = useRef({ chat: chatId, newest: last?.id ?? null, live });
  useLayoutEffect(() => {
    const el = box.current;
    const was = seen.current;
    const now = { chat: chatId, newest: messages.at(-1)?.id ?? null, live: liveIds(messages) };
    seen.current = now;
    if (!el) return;
    if (now.chat !== was.chat || now.newest !== was.newest) following.current = true;
    if (!following.current) return;
    const landed = messages.find((m) => m.mode === "meetings" && was.live.includes(m.id) && !now.live.includes(m.id));
    const block = landed && el.querySelector<HTMLElement>(`[data-answer="${landed.id}"]`);
    if (block && block.offsetHeight > el.clientHeight) {
      block.scrollIntoView({ block: "start" });
      following.current = false;
      setOffFoot(true);
    } else {
      el.scrollTop = el.scrollHeight;
      setOffFoot(false);
    }
  }, [messages, chatId, answers.talking, talkSays]);

  function onScroll() {
    const el = box.current;
    if (!el) return;
    const atFoot = el.scrollHeight - el.scrollTop - el.clientHeight < NEAR_FOOT_PX;
    following.current = atFoot;
    setOffFoot(!atFoot);
  }

  function jump() {
    const el = box.current;
    if (el) el.scrollTop = el.scrollHeight;
    following.current = true;
    setOffFoot(false);
    onJumped();
  }

  const talked = pairs.length > 0;
  return (
    <div className="relative flex min-h-0 flex-1 flex-col">
      <div
        ref={box}
        onScroll={onScroll}
        data-testid="thread-scroll"
        className={cn(
          "flex min-h-0 flex-1 flex-col overflow-y-auto px-[var(--gutter)]",
          talked ? "pb-8 [mask-image:linear-gradient(to_bottom,transparent,black_12px,black_calc(100%-28px),transparent)]" : "pb-1",
        )}
      >
        {talked ? (
          <div className="sheet measure -mx-2.5 flex flex-col gap-[18px] pt-3">
            {pairs.map((pair) => (
              <Exchange
                key={pair.question?.id ?? pair.answer?.id}
                question={pair.question}
                answer={pair.answer}
                last={pair.answer !== null && pair.answer.id === lastGeneral}
                actions={answers}
              />
            ))}
          </div>
        ) : (
          // the starters, 16px above the box, with no fade
          <div className="mt-auto pt-4">{empty}</div>
        )}
      </div>
      {offFoot && talked && <JumpToLatest onJump={jump} />}
      <p role="status" className="sr-only">
        {says.text}
      </p>
    </div>
  );
}

/** A question and its answer. The question is a band row across the sheet, wrapping anywhere, with
 *  a detent on the rule beside its first line. */
function Exchange({ question, answer, last, actions }: Pair & { last: boolean; actions: AnswerActions }) {
  const id = useId();
  return (
    <section aria-labelledby={question ? id : undefined} data-answer={answer?.id} className="scroll-mt-3">
      {question && (
        <div className="question-row sheet-row bg-band">
          <h2 id={id} className="sheet-point py-[11px] font-semibold whitespace-pre-line [overflow-wrap:anywhere]">
            {question.text}
          </h2>
          <span className="sheet-mid on-rule pt-[17px]">
            <span className="detent" />
          </span>
        </div>
      )}
      {answer && <AnswerRows message={answer} question={question} last={last} actions={actions} />}
    </section>
  );
}

/** On the rule at the thread's foot, drawn as a time tab; folded to its arrow on a narrow sheet. */
function JumpToLatest({ onJump }: { onJump: () => void }) {
  return (
    <div className="pointer-events-none absolute inset-x-[var(--gutter)] bottom-0.5">
      <div className="sheet measure -mx-2.5">
        <div className="sheet-row">
          <span className="sheet-mid py-0">
            <button type="button" onClick={onJump} className="jump-latest pointer-events-auto">
              <DownIcon />
              <span className="jump-label">{strings.jumpToLatest}</span>
            </button>
          </span>
        </div>
      </div>
    </div>
  );
}
