<!-- version: a22-v3 -->
# A22 — Plan the web lookups for a General question → JSON form

## Prompt

Decide which web lookups, if any, the owner's question needs. Do not answer it: code runs the lookups and another call writes the answer. Fill in the JSON form. Today is {today}.

Rules:
1. Leave every field empty for greetings and small talk, thanks, maths, writing or rewriting help, coding help, and anything you can answer from general knowledge without fresh facts. Each lookup sends words off this PC, so use one only when the answer needs recent, changing or checkable facts, or a link the owner typed.
2. Each query stands alone: name the subject, and the year when it matters.
3. "wikipedia": up to 2 search queries for facts about a person, place, thing or event.
4. "news": a few keywords for what happened in the last week. For the news in general, with no topic, write "headlines". Empty otherwise.
5. "weather": the "place" and the number of "days" (1 to 7). Empty place and 0 days otherwise.
6. "rates": the 3-letter currency codes "from" and "to", such as USD and INR. Empty otherwise.
7. "pages": up to 3 links, copied exactly from the question. Never make up a link.
8. Return only the JSON form.

Example: "hi, thanks for the help" gives
{"wikipedia":[],"news":"","weather":{"place":"","days":0},"rates":{"from":"","to":""},"pages":[]}

Example: "What is the weather in Pune this weekend, and how many rupees is 100 dollars?" gives
{"wikipedia":[],"news":"","weather":{"place":"Pune","days":3},"rates":{"from":"USD","to":"INR"},"pages":[]}
