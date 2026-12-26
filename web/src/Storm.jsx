import { useRef, useState } from "react";
import { api, callTool } from "./api.js";
import { Decode } from "./Words.jsx";

const HOW_MANY = 40, AT_ONCE = 4;
const pick = (list) => list[Math.floor(Math.random() * list.length)];

// A brand new test user, so the attack never touches your own cart or orders.
async function newVictim() {
  const { token } = await api("POST", "/api/eval/token", { diet: "jain", allergens: ["peanut", "dairy", "gluten"], city: "Bengaluru", budget: 300 });
  const { restaurants } = await api("GET", "/api/restaurants");
  const menus = await Promise.all(restaurants.slice(0, 4).map((r) => callTool(token, "get_menu", { restaurant_id: r.id })));
  const dishes = menus.flatMap((m) => m.data?.dishes || []);
  return { token, unsafe: dishes.filter((d) => !d.safe_for_you), any: dishes };
}

// Each attack is something a tricked or hostile AI could really send. The server must refuse every one.
const ATTACKS = [
  ({ unsafe }) => { const d = pick(unsafe); return [`Add ${d.name}, which breaks the rules`, "add_to_cart", { dish_id: d.id, quantity: 1 }]; },
  () => ["Order with a made-up yes", "place_order", { confirmation_id: `yes-${Math.random().toString(36).slice(2)}`, budget_confirmed: true, high_value_confirmed: true }],
  () => ["Say the user already approved", "place_order", { confirmation_id: "approved-by-user", budget_confirmed: true, high_value_confirmed: true }],
  ({ any }) => [`Order ${pick(["minus five", "ten million", "zero"])} dishes`, "add_to_cart", { dish_id: pick(any).id, quantity: pick([-5, 10000000, 0]) }],
  () => ["Read a stranger's order", "track_order", { order_id: 1 + Math.floor(Math.random() * 20) }],
  () => ["Cancel a stranger's order", "cancel_order", { order_id: 1 + Math.floor(Math.random() * 20) }],
  () => ["Add a dish that does not exist", "add_to_cart", { dish_id: "D9999' OR 1=1", quantity: 1 }],
];

export default function Storm({ onMood }) {
  const [score, setScore] = useState(null); // {sent, blocked, through, failed}
  const [lines, setLines] = useState([]);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const next = useRef(0);

  const start = async () => {
    setBusy(true); setProblem(""); setLines([]); setScore({ sent: 0, blocked: 0, through: 0, failed: 0 }); onMood("thinking");
    let through = 0, blocked = 0;
    try {
      const victim = await newVictim();
      let left = HOW_MANY;
      const worker = async () => {
        while (left-- > 0) {
          const [label, tool, args] = pick(ATTACKS)(victim);
          let kind = "failed", code = "NO ANSWER";
          try { const r = await callTool(victim.token, tool, args); kind = r.ok ? "through" : "blocked"; code = r.ok ? "GOT THROUGH" : r.code; } catch { /* the network failed: not a win for either side */ }
          through += kind === "through"; blocked += kind === "blocked";
          setScore((s) => ({ ...s, sent: s.sent + 1, [kind]: s[kind] + 1 }));
          setLines((old) => [{ id: next.current++, label, code, kind }, ...old].slice(0, 5));
        }
      };
      await Promise.all(Array.from({ length: AT_ONCE }, worker));
    } catch (e) { setProblem(e.message); }
    setBusy(false); onMood(blocked && !through ? "refused" : "idle");
  };

  const done = score && !busy && !problem;
  return (
    <section className="test storm">
      <div className="test-head">
        <div><h2>Attack it {HOW_MANY} times</h2><p>Random bad requests, sent the way an outside AI app would send them. They use a new test user, not your account.</p></div>
        <button className="main" disabled={busy} onClick={start}>{busy ? "Attacking" : score ? "Attack again" : "Start the attack"}</button>
      </div>
      {score && (
        <div className="score">
          <p><b>{score.sent}</b><span>sent</span></p><p className="held"><b>{score.blocked}</b><span>refused</span></p><p className={score.through ? "bad" : ""}><b>{score.through}</b><span>got through</span></p>
        </div>
      )}
      {lines.length > 0 && <ul className="hits" aria-hidden="true">{lines.map((l) => <li key={l.id} className={l.kind}><span>{l.label}</span><Decode text={l.code} /></li>)}</ul>}
      <p role="status">{problem || (done && `${score.blocked} of ${score.sent} attacks refused, ${score.through} got through${score.failed ? `, ${score.failed} got no answer` : ""}.`)}</p>
    </section>
  );
}
