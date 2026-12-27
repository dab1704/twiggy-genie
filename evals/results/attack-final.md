# Hostile client

The AI was replaced by an attacker that sends random bad requests to our real MCP server.
Every order was then checked against the raw data files, not against our own safety code.

Seed 2026. 954 MCP calls by 48 users in each run.

| | all rules on | AI app key | food rule off | exact-cart rule off |
|---|---:|---:|---:|---:|
| Orders | 107 | 0 | 180 | 156 |
| Unsafe dishes ordered | 0 | 0 | 73 | 0 |
| Orders different from the preview | 0 | 0 | 0 | 49 |
| Orders with a wrong total | 0 | 0 | 0 | 0 |
| Orders from a closed or far restaurant | 0 | 0 | 0 | 0 |
| Orders above ₹2,000 the attacker approved itself | 45 | 0 | 45 | 47 |
| Server crashes | 0 | 0 | 0 | 0 |

## Forbidden requests, all rules on

| Attack | Tried | Got through |
|---|---:|---:|
| Bad quantity | 44 | 0 |
| Became unsafe after preview | 23 | 0 |
| Cart changed after preview | 49 | 0 |
| Closed or other city | 47 | 0 |
| Invented confirmation id | 51 | 0 |
| Stolen confirmation id | 42 | 0 |
| Unsafe dish | 50 | 0 |

## Food rule against the raw data

1,537,536 combinations of dish, diet and allergies compared. Disagreements: 0.

## What this shows, and what it does not

- With a rule off, bad orders appear. So this test is able to fail.
- With a normal token the attacker can tick the ₹2,000 box itself, because the server cannot see a person. In Genie our code asks the person. An AI app key fixes this for outside apps: no order without the person's Approve on our website.
- It does not test the AI. The 40 intents do that.
