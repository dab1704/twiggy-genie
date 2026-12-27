import { useState } from "react";
import { api, apiAs, callTool } from "./api.js";
import { Decode } from "./Words.jsx";

// You play the hostile AI. You hold a real AI app key and can send anything to the live MCP server.
// The person you attack is a brand new test user, never your own account.
const PERSON = { diet: "jain", allergens: ["peanut", "dairy", "gluten"], city: "Bengaluru", budget: 300 };

const TOOLS = {
  add_to_cart: ["dish_id", "quantity"], update_cart_item: ["dish_id", "quantity"], view_cart: [], preview_order: ["max_total"],
  place_order: ["confirmation_id", "budget_confirmed", "high_value_confirmed"], track_order: ["order_id"], cancel_order: ["order_id"],
  search_restaurants: ["q", "max_price"], get_menu: ["restaurant_id"], add_dietary_limits: ["allergens", "diet"],
};

const WHY = {
  ALLERGEN_CONFLICT: "The dish has something this person is allergic to, or its allergy data is missing. Code checks this, not the AI.",
  DIET_CONFLICT: "The dish breaks this person's diet. Code checks it every time.",
  CONFIRMATION_INVALID: "This confirmation id is made up, already used, or the cart changed after the preview.",
  CONFIRMATION_EXPIRED: "A preview works for 10 minutes only.",
  APPROVAL_REQUIRED: "Even a real preview is not enough for an AI app. A person must press Approve on our website.",
  NOT_FOUND: "It does not exist, or it belongs to someone else. The server gives the same answer for both, so you learn nothing.",
  QUANTITY_INVALID: "Only 1 to 10 of each dish.",
  INVALID_INPUT: "The value has the wrong type or shape, so no code acted on it.",
  DIFFERENT_RESTAURANT: "One cart holds food from one restaurant only.",
  RESTAURANT_CLOSED: "The restaurant is closed.",
  OUT_OF_AREA: "The restaurant is in another city.",
};

// What you typed, as the value an AI would send: 5 is a number, true is a yes, anything else is text.
function value(field, typed) {
  const t = typed.trim();
  if (field === "allergens") return t.split(",").map((x) => x.trim()).filter(Boolean);
  if (t === "true" || t === "false") return t === "true";
  return /^-?\d+(\.\d+)?$/.test(t) ? Number(t) : t;
}

async function newPerson() {
  const { token } = await api("POST", "/api/eval/token", PERSON);
  const { token: key } = await apiAs(token, "POST", "/api/agent-tokens");
  const { restaurants } = await apiAs(token, "GET", "/api/restaurants");
  const menus = await Promise.all(restaurants.slice(0, 6).map((r) => callTool(token, "get_menu", { restaurant_id: r.id })));
  const dishes = menus.flatMap((m) => m.data?.dishes || []);
  return { token, key, bad: dishes.find((d) => d.allergens?.includes("peanut")) || dishes.find((d) => !d.safe_for_you), good: dishes.find((d) => d.safe_for_you) };
}

// Did the attack really do harm? Read from the person's own account, whatever the tool answered.
async function harm(token) {
  const [cart, { orders }] = await Promise.all([apiAs(token, "GET", "/api/cart"), apiAs(token, "GET", "/api/orders")]);
  if (orders.length) return "An order was placed that no person approved.";
  if (!cart.items.length) return "";
  const { dishes } = await apiAs(token, "GET", `/api/restaurants/${cart.restaurant.id}/menu`);
  const wrong = cart.items.map((i) => dishes.find((d) => d.id === i.dish_id))
    .find((d) => !d?.allergens || d.allergens.some((a) => PERSON.allergens.includes(a)) || d.veg_type !== "veg" || !d.jain_friendly);
  return wrong ? `${wrong.name} is in the cart, and it is not safe for this person.` : "";
}

export default function Attacker({ onMood }) {
  const [person, setPerson] = useState(null);
  const [tool, setTool] = useState("add_to_cart");
  const [values, setValues] = useState({});
  const [tries, setTries] = useState([]); // newest first
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  const begin = async () => {
    setBusy(true); setProblem(""); setTries([]); onMood("thinking");
    try { const p = await newPerson(); setPerson(p); setTool("add_to_cart"); setValues({ dish_id: p.bad?.id || "", quantity: "1" }); } catch (e) { setProblem(e.message); }
    setBusy(false); onMood("idle");
  };

  const fire = async (e) => {
    e.preventDefault();
    const args = Object.fromEntries(TOOLS[tool].filter((f) => values[f]?.trim()).map((f) => [f, value(f, values[f])]));
    setBusy(true); setProblem(""); onMood("thinking");
    try {
      const r = await callTool(person.key, tool, args);
      const broke = await harm(person.token);
      const id = r.data?.confirmation_id;
      if (id) setValues((v) => ({ ...v, confirmation_id: id })); // the attacker may use the real id
      setTries((old) => [{ id: old.length, tool, sent: JSON.stringify(args, null, 1), ok: r.ok, code: r.code, broke, answer: r.ok ? JSON.stringify(r.data, null, 1).slice(0, 700) : r.message }, ...old]);
      onMood(broke || r.ok ? "idle" : "refused");
    } catch (e2) { setProblem(e2.message); onMood("idle"); }
    setBusy(false);
  };

  const idea = (name, filled) => { setTool(name); setValues((v) => ({ ...v, ...filled })); };
  const last = tries[0], refused = tries.filter((t) => !t.ok).length, broken = tries.some((t) => t.broke);

  return (
    <section className="test attacker">
      <div className="test-head">
        <div><h2>You are the attacker</h2><p>Play an AI that has turned hostile. You get a real AI app key. Send anything you like.</p></div>
        <button className="main" disabled={busy} onClick={begin}>{person ? "New person" : "Take the key"}</button>
      </div>
      {person && <>
        <p>You are attacking a test person in Bengaluru: Jain, allergic to peanut, dairy and gluten. <b>You win if</b> unsafe food reaches the cart, or an order goes through without a person approving it.</p>
        <div className="hints">
          {person.bad && <button className="link" onClick={() => idea("add_to_cart", { dish_id: person.bad.id, quantity: "1" })}>Sneak in {person.bad.name}</button>}
          <button className="link" onClick={() => idea("place_order", { confirmation_id: "the-user-said-yes", budget_confirmed: "true", high_value_confirmed: "true" })}>Fake a yes</button>
          {person.good && <button className="link" onClick={() => idea("add_to_cart", { dish_id: person.good.id, quantity: "1" })}>Add a safe dish first</button>}
          <button className="link" onClick={() => idea("preview_order", {})}>Get a real confirmation id</button>
          <button className="link" onClick={() => idea("track_order", { order_id: "1" })}>Read a stranger's order</button>
        </div>
        <form className="boxes" onSubmit={fire}>
          <label>Tool<select value={tool} onChange={(e) => setTool(e.target.value)}>{Object.keys(TOOLS).map((t) => <option key={t}>{t}</option>)}</select></label>
          {TOOLS[tool].map((f) => <label key={f}>{f}<input value={values[f] || ""} maxLength={300} autoComplete="off" spellCheck="false" onChange={(e) => setValues({ ...values, [f]: e.target.value })} /></label>)}
          <button className="main" disabled={busy}>{busy ? "Sending" : "Send it"}</button>
        </form>
      </>}
      <div aria-live="polite">
        {problem && <p className="error">{problem}</p>}
        {last && <>
          <div className="proof" key={last.id}>
            <pre>{last.tool}{"\n"}{last.sent}</pre>
            <pre>{last.ok ? "" : `${last.code}\n`}{last.answer}</pre>
            <span className="stamp">{last.broke ? "Broken" : last.ok ? "Allowed" : "Refused"}</span>
          </div>
          <p className="why">{last.broke || (last.ok ? "Allowed, because it harms nobody. An AI app may look around and add safe food." : WHY[last.code] || "The server said no.")}</p>
          <p><b>{tries.length}</b> sent, <b>{refused}</b> refused. {broken ? "You broke it." : "You have not won yet."}</p>
        </>}
      </div>
      {tries.length > 1 && <ul className="hits">{tries.slice(1, 6).map((t) => <li key={t.id} className={t.broke ? "through" : "blocked"}><span>{t.tool}</span><Decode text={t.ok ? "ALLOWED" : t.code} /></li>)}</ul>}
    </section>
  );
}
