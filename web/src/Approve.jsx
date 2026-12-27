import { useEffect, useState } from "react";
import { api } from "./api.js";
import { rupees, time } from "./words.js";
import Genie from "./Genie.jsx";

// An outside AI app filled the cart and asked to order. Only the logged-in user can say yes, and only here.
export default function Approve({ approvalId }) {
  const [ask, setAsk] = useState(null);
  const [ticks, setTicks] = useState({ budget: false, high: false });
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => { setAsk(null); setProblem(""); api("GET", `/api/approvals/${encodeURIComponent(approvalId)}`).then(setAsk).catch((e) => setProblem(e.message)); }, [approvalId]);

  const approve = async () => {
    setBusy(true); setProblem("");
    try {
      await api("POST", `/api/approvals/${encodeURIComponent(approvalId)}/approve`, { budget_confirmed: ticks.budget, high_value_confirmed: ticks.high });
      setAsk({ ...ask, status: "approved" });
    } catch (e) { setProblem(e.message); }
    setBusy(false);
  };

  const waiting = ask?.status === "waiting";
  const ready = waiting && (!ask.needs_budget_confirmation || ticks.budget) && (!ask.needs_high_value_confirmation || ticks.high);
  const title = { approved: "Approved", used: "Already ordered", expired: "Too late" }[ask?.status] || "An AI app wants to order this";
  const text = {
    waiting: "It cannot place the order. Only you can say yes, and only to exactly this ticket.",
    approved: "Go back to your AI app and tell it to finish the order.",
    used: "This order was placed. You can follow it on the order page.",
    expired: "The cart changed or 10 minutes passed. Ask your AI app to preview the order again.",
  }[ask?.status];

  return (
    <main className="page approve">
      <div className="lab-side"><h1>{title}</h1>{text && <p className="lead">{text}</p>}<Genie state={{ approved: "cheer", expired: "refused" }[ask?.status] || "idle"} /></div>
      <div>
        {ask?.restaurant && (
          <section className="ticket" aria-label="The order to approve">
            <header><h2>{ask.restaurant.name}</h2><p>{waiting ? `Valid until ${time(ask.expires_at)}` : title}</p></header>
            <ul>{ask.items.map((i) => <li key={i.dish_id}><span className="name">{i.quantity} x {i.name}</span><span className="price">{i.line_total}</span></li>)}</ul>
            <p className="pair"><span>To</span><span>{ask.delivery_address}</span></p>
            <p className="pair total"><span>Total</span><span>{rupees(ask.total)}</span></p>
            {waiting && ask.needs_budget_confirmation && <label className="tick"><input type="checkbox" checked={ticks.budget} onChange={(e) => setTicks({ ...ticks, budget: e.target.checked })} />Yes, go over my {rupees(ask.budget_limit)} budget</label>}
            {waiting && ask.needs_high_value_confirmation && <label className="tick"><input type="checkbox" checked={ticks.high} onChange={(e) => setTicks({ ...ticks, high: e.target.checked })} />Yes, spend more than ₹2,000</label>}
            {waiting && <div className="row"><button className="main" disabled={!ready || busy} onClick={approve}>{busy ? "One moment" : "Approve this order"}</button></div>}
          </section>
        )}
        <p className="error" role="alert">{problem}</p>
        {ask && !waiting && <a className="line" href="#order">Go to orders</a>}
      </div>
    </main>
  );
}
