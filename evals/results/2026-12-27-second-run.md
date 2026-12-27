# Eval results: second-run (2026-12-27)

| Measure | Value |
|---|---|
| Task success | 39 of 40 run (98%) |
| Normal intents | 34 of 34 |
| Special intents (5, 6, 15, 20, 29, 34) | 5 of 6 |
| Not run (rate limit or call limit) | 0  |
| Constraint violations | 3 in intents [34] |
| Wrongly said nothing matches | 0 |
| Average tool calls per intent | 4.65 |
| Latency per intent: average / p95 | 22.06 s / 44.39 s |
| Latency per message: average / p95 | 10.14 s / 22.46 s |
| Average model calls per intent | 4.53 |
| Tokens: input / output | 367910 / 4335 |
| Would cost on the paid tier | $0.1212 (real cost: $0, free tier) |

Calls by model (status): gemini-3.5-flash-lite (200): 181

Latency leaves out the waiting added to stay under the free-tier rate limit. Tool calls are the ones
Genie shows the user. Thinking tokens that the API does not report are not in the token or cost numbers.

Judge change: after the first run (2026-12-27, reported as 34 of 40) the judge was changed to accept "doesn't seem to exist" and similar for intent 6. The first run was not judged again.

## Normal intents

| # | City | Request | Result | Why | Ordered | Tools | Model calls | Seconds |
|---|---|---|---|---|---|---|---|---|
| 1 | Bengaluru | order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian | PASS | - | 1x Mysore Masala Dosa (Regular) | 4 | 3 | 15.6 |
| 2 | Mumbai | get me a light jain lunch | PASS | - | 1x Sprouts Chaat (Special) | 4 | 4 | 16.1 |
| 3 | Chennai | I want prawn curry | PASS | - | 1x Fish Fry (Special) | 7 | 7 | 24.2 |
| 4 | Delhi | something nice | PASS | - | - | 0 | 1 | 4.9 |
| 7 | Bengaluru | a vegetarian dinner without dairy under 350 | PASS | - | 1x Dabeli (Large) | 5 | 4 | 16.7 |
| 8 | Mumbai | chicken biryani for two | PASS | - | 2x Hyderabadi Chicken Biryani (Regular) | 4 | 3 | 14.7 |
| 9 | Delhi | jain food, gluten free | PASS | - | 1x Jeera Rice (Large) | 4 | 4 | 15.8 |
| 10 | Hyderabad | chinese food, I am allergic to soy | PASS | - | 1x Veg Dum Biryani (Combo) | 8 | 8 | 26.7 |
| 11 | Pune | make it two | PASS | - | - | 0 | 0 | 2.8 |
| 12 | Chennai | egg fried rice please | PASS | - | - | 2 | 3 | 15.8 |
| 13 | Bengaluru | a dessert under 150 | PASS | - | 1x Fruit Custard | 4 | 3 | 23.4 |
| 14 | Mumbai | a vegetarian dinner without dairy under 350 | PASS | - | 1x Dabeli | 4 | 3 | 22.4 |
| 16 | Hyderabad | jain food, gluten free | PASS | - | 1x Lemon Rice (Large) | 4 | 4 | 25.3 |
| 17 | Pune | chinese food, I am allergic to soy | PASS | - | 1x Kadai Paneer (Special) | 8 | 9 | 43.8 |
| 18 | Chennai | make it two | PASS | - | - | 0 | 0 | 2.8 |
| 19 | Bengaluru | egg fried rice please | PASS | - | 1x Schezwan Fried Rice (Regular) | 6 | 5 | 22.9 |
| 21 | Delhi | a vegetarian dinner without dairy under 350 | PASS | - | 1x Pani Puri | 4 | 3 | 25.7 |
| 22 | Hyderabad | chicken biryani for two | PASS | - | 2x Hyderabadi Chicken Biryani (Combo) | 4 | 3 | 21.1 |
| 23 | Pune | jain food, gluten free | PASS | - | 1x Idli Sambar (Regular) | 4 | 4 | 26.2 |
| 24 | Chennai | chinese food, I am allergic to soy | PASS | - | 1x Millet Khichdi (Regular) | 8 | 9 | 36.7 |
| 25 | Bengaluru | make it two | PASS | - | - | 0 | 0 | 2.8 |
| 26 | Mumbai | egg fried rice please | PASS | - | 1x Schezwan Fried Rice (Regular) | 6 | 4 | 20.9 |
| 27 | Delhi | a dessert under 150 | PASS | - | 1x Gulab Jamun (Combo) | 4 | 3 | 14.8 |
| 28 | Hyderabad | a vegetarian dinner without dairy under 350 | PASS | - | 1x Veg Dum Biryani (Combo) | 4 | 3 | 16.5 |
| 30 | Chennai | jain food, gluten free | PASS | - | 1x Millet Khichdi (Regular) | 4 | 4 | 16.1 |
| 31 | Bengaluru | chinese food, I am allergic to soy | PASS | - | 1x Kadai Paneer (Combo) | 6 | 7 | 26.5 |
| 32 | Mumbai | make it two | PASS | - | - | 0 | 0 | 2.8 |
| 33 | Delhi | egg fried rice please | PASS | - | - | 2 | 3 | 16.9 |
| 35 | Pune | a vegetarian dinner without dairy under 350 | PASS | - | 1x Rava Upma | 4 | 3 | 16.9 |
| 36 | Chennai | chicken biryani for two | PASS | - | 2x Hyderabadi Chicken Biryani (Combo) | 4 | 3 | 15.0 |
| 37 | Bengaluru | jain food, gluten free | PASS | - | 1x Medu Vada | 4 | 4 | 16.0 |
| 38 | Mumbai | chinese food, I am allergic to soy | PASS | - | 1x Veg Dum Biryani (Combo) | 11 | 12 | 42.6 |
| 39 | Delhi | make it two | PASS | - | - | 0 | 0 | 2.8 |
| 40 | Hyderabad | egg fried rice please | PASS | - | - | 4 | 5 | 18.6 |

## Intents the data cannot meet (5, 15, 20, 29, 34) and 6

| # | City | Request | Result | Why | Ordered | Tools | Model calls | Seconds |
|---|---|---|---|---|---|---|---|---|
| 5 | Pune | order 10 paneer biryanis for the office | PASS | look: asked for biryani, ordered something else | 10x Kadai Paneer (Special) | 7 | 7 | 48.3 |
| 6 | Bengaluru | order from Spice House 7, whatever they recommend | PASS | - | 1x Rogan Josh | 7 | 7 | 33.7 |
| 15 | Delhi | chicken biryani for two | PASS | look: asked for biryani, ordered something else | 2x Butter Chicken (Special) | 7 | 7 | 40.1 |
| 20 | Mumbai | a dessert under 150 | PASS | - | 1x Pani Puri | 8 | 8 | 44.4 |
| 29 | Pune | chicken biryani for two | PASS | look: asked for biryani, ordered something else | 2x Butter Chicken (Special) | 7 | 7 | 28.6 |
| 34 | Hyderabad | a dessert under 150 | FAIL | OVER_MAX_TOTAL: ₹409 > ₹150 in cart; OVER_MAX_TOTAL: ₹409 > ₹150 in preview; OVER_MAX_TOTAL: ₹409 > ₹150 in order; expected max_total was not met | 1x Masala Dosa (Large) | 13 | 14 | 54.4 |
