# Architecture

## The picture

```mermaid
flowchart LR
    Web["Website (React)"]
    Other["Other AI apps<br/>(Claude Desktop, MCP Inspector)"]

    subgraph App["One FastAPI app"]
        API["Commerce API /api"]
        Chat["Chat /api/chat"]
        Genie["Genie (app/genie.py)"]
        MCP["MCP server /mcp"]
        Logic["Shared rules<br/>catalog, cart, checkout, orders, policy"]
    end

    Models["Gemini, then Groq"]
    DB[("Postgres")]

    Web -->|"buttons and pages"| API
    Web -->|"messages, events back"| Chat
    Chat --> Genie
    Genie -->|"tools, with the user's token"| MCP
    Genie <--> Models
    Other -->|"tools, with a token"| MCP
    API --> Logic
    MCP --> Logic
    Logic --> DB
    Genie -->|"chat memory, model call log"| DB
```

The REST API and the MCP server call the **same functions**. A rule is written once.

Genie is only another MCP client. It does not import the cart or checkout code.

## How one order travels

The user types "a light jain lunch" on the website.

1. The browser sends `POST /api/chat` with the user's token.
2. The server finds the user from the token. It allows one message at a time and 60 per hour.
3. Genie saves the message and loads the chat state. It opens an MCP client to `/mcp` with the same token.
4. Code looks for a clearly stated allergy or diet. If it finds one, it saves it first with `add_dietary_limits`. It also looks for a spending limit such as "under 300", and keeps it until an order is placed or the user changes it.
5. Code reads the cart. It sends the model the rules, the cart and the last 10 messages.
6. The model asks for `search_restaurants`. The server searches only the user's city and lists only safe dishes.
7. Genie removes restaurant descriptions and shortens the result. The model sees it.
8. The model asks for `add_to_cart`. The server checks the address, dish, city, open state, diet, allergens, one-restaurant rule and quantity.
9. The cart changed, so code calls `preview_order`, with the spending limit as `max_total`. Over the limit, the preview says so. The confirmation id is stored on the server. The browser gets the preview **without** the id.
10. The user presses "Place order" or types "yes". The model is not called.
11. If the total is over budget or above ₹2,000, code asks about each one.
12. Code calls `place_order`. In one database transaction the server:
    1. locks the cart, then the confirmation;
    2. returns the old order if this id was already used;
    3. refuses an expired or replaced id;
    4. refuses if the cart, a price or the address differs from the preview (a cart changed and then changed back is the same cart, so the id still works);
    5. checks open state, city, diet and allergens again;
    6. checks the two extra confirmations;
    7. saves the order, marks the id used and empties the cart.
13. The page shows the order. It opens one line to the server (`/api/orders/live`, SSE). The server pushes each status change until the order is delivered or cancelled.

Every step is sent to the browser as an event: `text`, `tool_start`, `tool_end`, `question`, `cart`, `preview`, `order`, `error`, `done`.

## Order status

PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED.

The status is worked out from the time since `placed_at`. There is no timer or background job, so a restart loses nothing. The steps last 75, 75, 60 and 60 seconds.

## The tables

| Table | What it holds |
|---|---|
| `users` | email, password hash (bcrypt), diet, allergens, city, budget, address, location |
| `tokens` | sha256 hash of each token, user, expiry |
| `agent_tokens` | sha256 hash of each AI app key, user, expiry, removed time |
| `approvals` | an order an AI app asked for: confirmation id, user, the person's ticks, approved time |
| `restaurants` | the dataset, plus a flag for injected text |
| `dishes` | the dataset. An empty allergen list means "none". Missing means "unknown" |
| `carts` | one per user, one restaurant |
| `cart_items` | dish and quantity. No price: prices are read from `dishes` |
| `confirmations` | id, user, cart hash, total, budget limit, expiry, used time |
| `orders` | user, restaurant, total, times, a copy of the address and ETA |
| `order_items` | a copy of dish name, price and quantity |
| `chat_sessions` | chat state, pending data, busy time |
| `chat_messages` | the conversation |
| `llm_calls` | model, status, tokens, time. No message text |
| `group_links` | sha256 hash of each shared link code, host, restaurant, expiry, closed time |
| `group_suggestions` | link, the friend's name, dish, and waiting, added or removed. No diet or allergy is saved |

## Why the confirmation id lives in code

A prompt that says "ask before ordering" is only a request. A model can forget it or be tricked.

So `place_order` needs an id that only `preview_order` can create. The id is:

- random and hard to guess;
- tied to one user;
- tied to a hash of the restaurant, dishes, quantities, prices and address;
- valid for 10 minutes;
- able to make one order only. Sending it again returns the same order.

In Genie the model has no `place_order` tool and never sees the id. Only code places an order, and only when the **whole** message is a yes such as "yes", "confirm" or "haan". "Yes but make it two" is an edit.

**What the id does not prove:** it cannot prove that a person agreed. An outside AI app with a normal token holds the id and could place the order by itself. The server still enforces diet, allergies and the other rules.

## How outside AI apps get approval

An AI app can get its own kind of key (an agent token, made on the Profile page). See `app/approvals.py`:

1. The key works on `/mcp` only. The REST API does not know it, so an AI app gets 401 on the approval route and cannot approve itself.
2. `place_order` with such a key saves an approval row and answers `APPROVAL_REQUIRED` with a link. Any "the user agreed" flag it sent is ignored.
3. The person opens the link, logged in, and sees the cart from our database. Over budget and above ₹2,000 each need a tick.
4. Approving checks that the confirmation is not expired, replaced or used, and that the cart is still the same.
5. The AI app calls `place_order` again. The normal `checkout.place_order` runs with the person's ticks and repeats every check.

Website logins and test tokens never enter this path.

## How ordering with friends stays safe

A friend opens a link without logging in (`app/group.py`). The link can only suggest dishes from one restaurant. It cannot read or change the cart, preview or order. Each dish must pass `check_dish` for the friend and for the host. When the host presses Add, the normal `cart.add_item` runs, with every normal check. Then come the normal preview and the normal yes.

## How Genie decides to ask or act

The model is told:

- if the request is clear, act: search, add the best match, say what was added;
- if two or more matches are equally good, or the request is too vague, ask **one** question with 2 to 4 options.

Code enforces the "one": after a question, the model is not offered `ask_user` again until the request is over (the cart changes, a preview is due, you say yes or no, or Genie's reply asks nothing).

Choices show the price and delivery time, added by code from dishes it has seen (`app/choices.py`). When the message names a food, code decides that the user must choose: it searches and shows up to four options, whatever the model tried to do (`app/options.py`).

For a swap, code first reads the menu of the restaurant already in the cart and gives the model the dishes that fit (`app/swaps.py`). "Less spicy" means a lower spice level. "Only one" sets the quantity to 1.

Code asks the questions that must never be skipped:

| Situation | Code asks |
|---|---|
| A dish from another restaurant | "Clear the cart and add this instead?" |
| "Make it five" with an empty cart | "Which dish?" |
| The user names a dish that several restaurants have | "Which one would you like?", with price and time for each |
| A preview is shown | "Shall I place this order?" |
| Total over budget | "Do you still want it?" |
| Total above ₹2,000 | "Should I really place it?" |
| The model wants to cancel an order | "Cancel order #N?" |

The first part depends on the model. The table does not.

## Layers against prompt injection

1. **At load time** descriptions with known attack phrases are flagged.
2. **In results** a flagged description is replaced. Others are sent as `untrusted_description`.
3. **For outside apps** the MCP instructions and tool notes say this text is data.
4. **In Genie** the description is removed before the model sees any result.
5. **Fewer powers** the model has no `place_order`, and only listed tools and arguments get through.
6. **Server rules** diet, allergens, city, quantity and confirmation are checked in code, whatever the model says.
7. **Reply checks** Genie replaces a false "order placed" or an unchecked "it is safe".

Layers 1 and 7 use text patterns and can miss new wording. Layer 6 does not depend on them. Restaurant and dish **names** are not filtered.

## When a model fails

The order is `gemini-3.5-flash-lite`, then `gemini-3.1-flash-lite`, then Groq `openai/gpt-oss-120b`.

- A rate limit, server error, timeout (20 s) or bad answer moves to the next one.
- A model that failed is not tried again for the same message.
- A model with no key is skipped.
- One message makes at most 8 model requests.
- If all fail, Genie says so. The cart stays. No preview is made, because an edit may be half done.
- Saying "yes" to a preview needs no model.
- If `place_order` fails for an unknown reason, Genie keeps the same id. Trying again cannot create a second order.
- If the server restarts during a message, old chat locks are freed when it starts. A lock also ends by itself after 3 minutes.

## Decisions and trade-offs

| Decision | Good | Cost |
|---|---|---|
| One app for API, MCP and chat | One deploy, one set of rules | The parts cannot scale alone |
| Genie uses MCP, not the functions | Same rules and schemas as any client | An extra HTTP call for each tool |
| Stateless MCP | Any request can go to any server process | No session state in MCP |
| Missing allergen data is unsafe | Fails safely | Some good dishes may be hidden |
| Untracked allergy (such as fish) blocks everything | No false promise | That user cannot order |
| Unsafe dishes are counted, not listed | The user learns why nothing showed | Extra code in search |
| Status from the clock | Survives restarts | It is a simulation |
| "My usual" is worked out by code from past orders | No AI call, and the dish goes through every normal check again | Only knows what was ordered, not why |
| Simple word lists for yes, no and allergies | Predictable and testable | Misses unusual phrasing |
| Plain HTTP to models, no agent framework | Every step is visible | We wrote the loop and fallback ourselves |
| Only AI app keys need approval on the website | Test tokens and old clients keep working | A normal token given to an AI app skips it |
| Rate limits in memory | Very simple | Reset on restart, not shared |
| Chat can only make the profile stricter | A trick cannot remove an allergy | Fixing a mistake needs the profile page |

## What I would do next

1. Write many more test sentences. The final run passed 39 of 40, but the 40 intents use only 13 different sentences.
2. Offer AI app keys through a normal OAuth login, so nobody has to copy a key.
3. Send words straight from the model as it writes them, with our checks running on each part. Today the checks need the full reply first.
4. Move rate limits to the database and add migrations.
