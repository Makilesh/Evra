// A meeting's questions as this window hears of them (ask replies, question.updated): an answer
// never goes back to "asking", and one heard while its meeting loads is laid over what Python read.
import type { MeetingDetail, Question } from "@/bridge";

/** A question never goes back to "asking": a settled copy wins over an asking one. */
function later(known: Question, incoming: Question): Question {
  return known.state !== "asking" && incoming.state === "asking" ? known : incoming;
}

/** The question merged in place, or added when the list doesn't have it yet. */
export function withQuestion(questions: Question[], question: Question): Question[] {
  const index = questions.findIndex((q) => q.id === question.id);
  if (index < 0) return [...questions, question];
  return questions.map((q, i) => (i === index ? later(q, question) : q));
}

/** Every question view this window has heard of, by meeting, then by question. */
export type Heard = Map<string, Map<string, Question>>;

export function hear(heard: Heard, meetingId: string, question: Question): void {
  const byId = heard.get(meetingId) ?? new Map<string, Question>();
  const known = byId.get(question.id);
  byId.set(question.id, known ? later(known, question) : question);
  heard.set(meetingId, byId);
}

/** A meeting as Python read it, with the questions heard of since laid over its own. */
export function withHeard(detail: MeetingDetail, heard: Map<string, Question> | undefined): MeetingDetail {
  if (!heard) return detail;
  let questions = detail.questions;
  for (const question of heard.values()) questions = withQuestion(questions, question);
  return { ...detail, questions };
}
