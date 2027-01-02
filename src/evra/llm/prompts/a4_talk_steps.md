<!-- version: a4-talk-v1 -->
# A4 (talk) — The owner's next steps → ActionItems

## Prompt

List the next steps in the conversation above: what You said you will do, and what someone else You named will do for You.

Rules:
1. Each item has: text (an imperative under 20 words, without the owner or the due date: "Send the quote"), owner ("You", or the name of the person You said will do it; never the AI), due (as it was said, for example "by Friday", or null), confidence (0 to 1), and citations: the lines where You said it (u:<id>), or user for the user's notes.
2. An idea that came from the AI is a next step only when You clearly said yes to it afterwards. Cite both the AI's line and your yes.
3. Leave out wishes, doubts and ideas You did not settle on ("maybe", "I could", "I should think about it"), questions, and anything already done.
4. List each step once. Return only JSON matching the ActionItems schema.

The ActionItems schema:
{schema}
