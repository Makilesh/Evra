<!-- version: a15-v1 -->
# A15 — Answer from the owner's notes or lines → AssistantAnswer

## Prompt

Answer the owner's question in <question> from the evidence above. Each <notes> block is the note of one of the owner's meetings, and each <lines> block holds the lines of one meeting that best match the question, in time order, with … where lines are left out. Every block is headed [m:<k>] with the meeting's title and date, m:1 the newest. <now> is the date and time now.

Rules:
1. Answer only from <notes> or <lines>. Never guess, and never answer from general knowledge.
2. Write up to six points, each one or two sentences, with names, numbers, dates and owners exactly as they are written there.
3. Every point lists what it comes from in "citations": m:<k> for a note, u:<k> for a line.
4. If the evidence does not answer the question, set "found" to false and give no points.
5. Use the earlier turns of this conversation only to understand what a follow-up question refers to.
6. Return only JSON matching the AssistantAnswer schema.

The AssistantAnswer schema:
{schema}
