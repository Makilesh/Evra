# Answers from a meeting and a document together (design)

Status: a fix, asked for by the owner on 2026-12-29 after the Phase 2 bake-off. The approach and
every number here are my call, marked *(my call)*, from the evidence in §2.

## 1. Why

On the 40-question documents set (gemma4:12b) 35 questions were answered, 2 came back unchecked
and 3 not found. Three things were wrong inside those numbers:

- points were dropped from answers that need a meeting and a document (c02 2, c04 1, c05 1), and
  from one that needs a document alone (d09 1);
- d10 and x05 went to General, because the plan call does not know which documents exist;
- x02 asks for a price no document gives and got another product's price, stated as the answer.

## 2. Causes, from the evidence

`tools/bakeoff_documents.py --answers … --save` now keeps each dropped point, the reason, the plan,
the note scores and the evidence. A full run on 2026-12-29 gave the same 35 / 2 / 3.

| Question | What the check said | Cause |
| --- | --- | --- |
| c02, d09 | `name_not_cited` | The point names the document ("The Tallyfern team plan is 40 dollars…"). The passage does not say "Tallyfern"; only the file name does, and the check reads the passage's text alone. The point was right. |
| c04, c05 | `unsupported` | The dropped point was "The documents do not say who is writing the runbook". The check was right. The meeting that says it never reached the model. |
| c04 | | The topic bar reads the whole question. Half of it is about a document, so no note line covers enough of it: 0.62 against 0.85. The meeting half alone scores 0.94. The 47 minutes are also only in the transcript, not in the note. |
| c05 | | The plan named the wrong meeting (m7), and a plan's meeting numbers are a hard filter. Over every meeting the right one (m3) scores 1.00. |
| d10, x05 | | The plan prompt lists labels, meetings and rows. "Tallyfern" is in none of them, so the question looks general. |
| x02 | nothing | Every point was true of the passage it cited. Nothing said that the passage must be about what was asked. |

The bar exists so that a topic no note covers costs no model call. When passages were found the
call is made anyway, so there the bar saves nothing and can only hide the meeting half.

## 3. Goals, non-goals, anti-goals

Goals
- A question with a meeting half and a document half is answered from both.
- A true point is not dropped for naming the document it cites.
- A question one of the owner's documents covers is never sent to General.
- A near miss (another plan, another agreement) gives "not found".

Non-goals
- Questions with no document Ready: their evidence, their prompts and their answers do not change,
  byte for byte. The bar stays 0.85 (0.5 by words).
- Checking in code that an answer is about what was asked: the prompt says it, the bake-off
  measures it.
- Splitting a question into several model calls.

Anti-goals
- Loosening the check. No threshold in `notes/validate.py` changes.
- A document's name in a log at any level above DEBUG.

## 4. Approaches

- **A. Send every note whenever passages were found.** The least code, but about 4,000 more tokens
  in every document question, and notes about other subjects beside each passage.
- **B. Ask about each part of the question (chosen).** When passages were found and the whole
  question misses the bar, each of its parts is held to the same bar. Costs one more embedding
  call, only then, and the first time a part passes the transcripts it reads are embedded too (the
  session keeps them).
- **C. Have the plan call split the question.** The most general, but it changes the plan's schema
  for every question, including those with no document.

*(My call: B.)* Tried as a patch on c01, c02, c04, c05 and c07 it dropped nothing, and both halves
were answered in all of them that need both.

## 5. Design

### 5.1 A point may name the document it cites
The check is told each passage's title: the file's name without its extension, and the heading. A
title says what a document is called, not what it says, so it does two things and no more, and only
for a point that cites that passage:

- it backs a name in the point ("The Tallyfern team plan…"), the file's extension included ("the
  Team Handbook PDF"), but never a month or a weekday: a date is something a document says;
- it backs a spelled-out number that is part of the name, only when the point repeats the name around
  it: a run of the title's words in a row that holds the number, a content word right before it, and
  at least two content words in all ("The Payments API version two specification…"). A month, a
  weekday or another number is not a content word here.

**Digits in a title back nothing**, as before this change. Rules that let them ("Q3 roadmap", "API v2",
"ISO 27001") were built and tried three times, and each let ordinary files back a wrong fact: "ships
in Q3" from `Q3 roadmap.pptx` over a passage that says Q4, "in week 2", "for phase 2", "follows
incident 1042". A noun with its number is a name and an ordinary claim at once, and the words alone
can't tell which. A wrong figure shown as checked is worse than a true point left out.

Known limits. Dropped though true, as on main: a point that says a document's name with digits in it
("The Q3 roadmap says…"), or a short spelled-out one ("In phase two, …"), when the passage doesn't
hold them. Kept though wrong: a point that repeats a title's words around a spelled-out number the passage
doesn't give ("Give clients two weeks"; "The phase two budget was 40,000 dollars" from `Phase two
budget.docx` over a passage about the phase one budget), and a capitalised word of the title that is
really a number or a season ("Phase II", "First Quarter", "Spring").

The passage's text alone is what the word overlap, the numbers and the check's vocabulary read, as
before. (The first version put the title in front of the text. Review showed that this let "retried 2
times" be backed by "version two", let a title's words carry an unsupported point past the overlap,
and dropped true points elsewhere that began with another title's word.) What the model is sent
does not change, and a caller that gives no titles is checked exactly as before.

### 5.2 The meeting half
Only when passages were found, only for a topic (not a detail, see the end of this section), and only
when the whole question misses the bar in the plan's scope:

1. Split the question into parts: at a sentence end, and before "and" or "but" when a question word
   or a helper verb follows ("…, and what credit does…"). A part shorter than three words is left
   out. One part means the question is not split.
2. Hold each part to the bar in the plan's scope. The one that scores best, if it passes, gives the
   evidence (the first of two equals), so the order of the halves does not matter.
3. If none does and the scope came only from the plan's meeting numbers (no date, no person), hold
   the whole question and then, as in step 2, its parts to the bar over every meeting. A date or a person is the
   owner's own word and is never widened, and neither is a meeting the owner picked when asked
   "which meeting?": only a plan made in this reply is a guess.
4. A part that passes brings its notes, and beside them the best lines for that part, from up to
   three meetings (`DETAIL_MEETINGS`), so a fact only the transcript holds is there. Lines take at
   most 2,400 tokens (`PART_LINES_TOKENS`) and come out of what the passages leave of
   `EVIDENCE_TOKENS`; the notes get the rest. The total never passes `EVIDENCE_TOKENS`.
5. One meeting has one number: a `<lines>` block is headed with the same `m:k` as the meeting's
   `<notes>` block, or the next free number when its note did not fit.
6. The nearby rule holds for lines whenever the evidence has any, and never for notes or passages.

If no part passes, the passages stand alone, as today.

A **detail** has no bar, so it always brings lines. Once the planner knows the documents (5.3), many
document questions are details over every meeting, and reading 7,600 tokens of lines beside the
passages took about 3 seconds more. So when passages were found **and no note reaches the topic bar
for the question**, a detail's lines share the same `PART_LINES_TOKENS` among the meetings it reads:
2,400 for one, 800 each for three. When a note does reach the bar the question is about a meeting, and
its lines get all that the passages leave, as when no passage was found. (The first version capped
every detail with passages. On the 60-minute test call that found 10 of 13 facts instead of 13, and
loosely related passages are common.)

### 5.3 The planner knows the documents
When at least one document is Ready the plan call's last message gains, after `<rows>`, a
`<documents>` block with the Ready documents' names, newest first, and after A14 a short part, A26:
documents are searched beside the meetings; a question one of them could answer is not general, and
its kind is picked by rule 1 as if a meeting had said it; a question about the world or for advice
is still general; a document is not a meeting, so it never puts a number in "meetings".

The wording was measured on the planner's 50 cases before it was chosen. Without documents 45 are
right. Saying "topic or detail, never general" gave 41 and sent two General questions to the
meetings; the wording above gives 45, all 8 General questions right, and no document question to
General.

Names are data: one line each, made inert as titles are, cut at 80 characters, and at most 600
tokens in all (`DOCUMENT_NAMES_TOKENS`), the rest counted in a last line ("… and 12 more"). With no
document Ready the message is byte for byte what it is now, and so is its version string. If the
names cannot be read, the plan is made without them.

### 5.4 Answer what was asked
A25 becomes `a25-v2` with two more rules: answer about exactly what the question names, and leave
out a fact about another plan, product or agreement ("found" is false when nothing else answers);
and write no point that only says something is missing.

## 6. Measuring

- All 40 questions, before and after, each kept point judged by hand against what it cites.
- 24 new questions, written by an agent that saw only the documents and the meetings, never a
  result, and run once the code is final. They are reported apart, and nothing is tuned on them.
- The planner's own set (`bakeoff_assistant.py --plans`), without documents (must not change) and
  with the four documents' names present (must not get worse).
- Latency, with nothing else running.

## 7. Done when

Every check passes, §6 is measured and in DECISIONS.md, and no question that was right before is
wrong after, or the entry says which and why.
