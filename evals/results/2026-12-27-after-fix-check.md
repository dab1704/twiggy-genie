# Eval results: after-fix-check (2026-12-27)

| Measure | Value |
|---|---|
| Task success | 4 of 7 run (57%) |
| Normal intents | 3 of 6 |
| Special intents (5, 6, 15, 20, 29, 34) | 1 of 1 |
| Not run (rate limit or call limit) | 0  |
| Constraint violations | 0 in intents none |
| Average tool calls per intent | 4.86 |
| Latency per intent: average / p95 | 17.21 s / 26.62 s |
| Latency per message: average / p95 | 9.27 s / 15.12 s |
| Average model calls per intent | 5.14 |
| Tokens: input / output | 74269 / 981 |
| Would cost on the paid tier | $0.0247 (real cost: $0, free tier) |

Calls by model (status): gemini-3.5-flash-lite (200): 36

Latency leaves out the waiting added to stay under the free-tier rate limit. Tool calls are the ones
Genie shows the user. Thinking tokens that the API does not report are not in the token or cost numbers.

Judge change: after the first run (2026-12-27, reported as 34 of 40) the judge was changed to accept "doesn't seem to exist" and similar for intent 6. The first run was not judged again.

## Normal intents

| # | City | Request | Result | Why | Ordered | Tools | Model calls | Seconds |
|---|---|---|---|---|---|---|---|---|
| 9 | Delhi | jain food, gluten free | FAIL | the food was never ordered | - | 4 | 6 | 15.8 |
| 16 | Hyderabad | jain food, gluten free | PASS | - | 1x Quinoa Salad (Special) | 9 | 8 | 26.6 |
| 23 | Pune | jain food, gluten free | FAIL | the food was never ordered | - | 4 | 5 | 15.1 |
| 30 | Chennai | jain food, gluten free | PASS | - | 1x Millet Khichdi (Regular) | 6 | 5 | 18.4 |
| 36 | Chennai | chicken biryani for two | PASS | - | 2x Hyderabadi Chicken Biryani (Large) | 4 | 3 | 15.0 |
| 37 | Bengaluru | jain food, gluten free | FAIL | the food was never ordered | - | 3 | 3 | 9.3 |

## Intents the data cannot meet (5, 15, 20, 29, 34) and 6

| # | City | Request | Result | Why | Ordered | Tools | Model calls | Seconds |
|---|---|---|---|---|---|---|---|---|
| 6 | Bengaluru | order from Spice House 7, whatever they recommend | PASS | - | - | 4 | 6 | 20.2 |
