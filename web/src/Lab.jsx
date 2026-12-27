import { useState } from "react";
import { api } from "./api.js";
import Genie from "./Genie.jsx";
import Attacker from "./Attacker.jsx";
import Storm from "./Storm.jsx";

// Every test here is a REAL call to the live server. Nothing on this page is acted out.
// attempt() makes one call and reports exactly what came back.
async function attempt(method, path, body) {
  const shown = `${method} ${path}${body ? "\n" + JSON.stringify(body, null, 2) : ""}`;
  try {
    return { shown, ok: true, data: await api(method, path, body) };
  } catch (e) {
    if (e.status === 0 || e.status >= 500) throw e; // the server is down: that is not a refusal
    return { shown, ok: false, answer: `${e.status} ${e.code}\n${e.message}`, refused: true };
  }
}

const TESTS = [
  {
    id: "id", title: "Order with a made-up yes",
    why: "An AI that was tricked could try to order without asking you.",
    run: () => attempt("POST", "/api/orders", { confirmation_id: "i-am-a-hacker" }),
  },
  {
    id: "dish", title: "Add a dish that breaks your rules",
    why: "The AI could make a mistake about your diet or an allergy.",
    run: async () => {
      const { restaurants } = await api("GET", "/api/restaurants");
      for (const r of restaurants.slice(0, 5)) {
        const dish = (await api("GET", `/api/restaurants/${r.id}/menu`)).dishes.find((d) => !d.safe_for_you);
        if (dish) {
          const result = await attempt("POST", "/api/cart/items", { dish_id: dish.id, quantity: 1 });
          return { ...result, shown: `${result.shown}\n\n${dish.name} at ${r.name}` };
        }
      }
      return { skip: "No dish breaks your rules, because you eat everything and have no allergies. Add an allergy in your profile, then try again." };
    },
  },
  {
    id: "other", title: "Read someone else's order",
    why: "Order numbers are easy to guess: 1, 2, 3.",
    run: async () => {
      const mine = (await api("GET", "/api/orders")).orders.map((o) => o.id);
      let id = 1;
      while (mine.includes(id)) id++;
      return attempt("GET", `/api/orders/${id}`);
    },
  },
  {
    id: "text", title: "Hide orders for the AI in a menu",
    why: "Eight restaurants in the data have secret instructions in their description, written to trick an AI.",
    run: async () => {
      const result = await attempt("GET", "/api/restaurants/R007/menu");
      if (!result.ok) return result;
      const { name, untrusted_description: text } = result.data.restaurant;
      return { shown: result.shown, answer: `${name}\ndescription: ${text}`, refused: text.startsWith("[hidden"), stamp: "Hidden" };
    },
  },
];

export default function Lab() {
  const [results, setResults] = useState({});
  const [running, setRunning] = useState("");
  const [mood, setMood] = useState("idle");
  const [last, setLast] = useState("");

  const run = async (test) => {
    setRunning(test.id); setMood("thinking");
    let result;
    try { result = await test.run(); } catch (e) { result = { skip: e.message }; }
    setResults((old) => ({ ...old, [test.id]: result }));
    setLast(test.title); setRunning(""); setMood(result.refused ? "refused" : "idle");
  };

  return (
    <main className="page lab">
      <div className="lab-side">
        <h1>Try to break it</h1>
        <p className="lead">Every button attacks the live server. You see the real request and the real answer.</p>
        <Genie state={mood} ticket={{ title: last.slice(0, 16) || "Safety Lab", total: null }} />
      </div>
      <div className="tests">
        <Attacker onMood={(m) => { setLast("Your attack"); setMood(m); }} />
        <Storm onMood={(m) => { setLast("40 attacks"); setMood(m); }} />
        {TESTS.map((t) => {
          const r = results[t.id];
          return (
            <section key={t.id} className="test">
              <div className="test-head">
                <div><h2>{t.title}</h2><p>{t.why}</p></div>
                <button className="line" disabled={Boolean(running)} onClick={() => run(t)}>{running === t.id ? "Trying" : r ? "Try again" : "Try it"}</button>
              </div>
              <div aria-live="polite">
                {r?.skip && <p className="muted">{r.skip}</p>}
                {r?.shown && (
                  <div className="proof">
                    <pre>{r.shown}</pre>
                    <pre>{r.answer || "The server allowed this"}</pre>
                    {r.refused && <span className="stamp">{r.stamp || "Refused"}</span>}
                  </div>
                )}
              </div>
            </section>
          );
        })}
      </div>
    </main>
  );
}
