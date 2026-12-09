<!-- version: a22-v1 -->
# A22 — Plan the web lookups for a General question → JSON form

## Prompt

Decide which web lookups, if any, the owner's question needs. Do not answer it: code runs the lookups and another call writes the answer. Fill in the JSON form. Today is {today}.

Rules:
1. Use a lookup only when the answer needs recent, changing or checkable facts, or a link the owner typed. Leave every field empty for explanations, writing, maths, advice and opinions.
2. Each query stands alone: name the subject, and the year when it matters.
3. "wikipedia": up to 2 search queries for facts about a person, place, thing or event.
4. "news": a few keywords for what happened lately, in the last week. Empty when the question is not about recent events.
5. "weather": the "place" and the number of "days" (1 to 7) for a weather question. Empty place and 0 days otherwise.
6. "rates": the 3-letter currency codes "from" and "to" for an exchange-rate question, such as USD and INR. Empty otherwise.
7. "pages": up to 3 links, copied exactly from the question. Never make up a link.
8. Return only the JSON form.
