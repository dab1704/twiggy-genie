import { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";
import { STAGES, rupees, time } from "./words.js";

const OVER = ["DELIVERED", "CANCELLED"];

export default function Orders({ refresh, onCount }) {
  const [orders, setOrders] = useState([]);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const list = (await api("GET", "/api/orders")).orders.slice(0, 3);
      onCount?.(list.length);
      setOrders(await Promise.all(list.map((o) => api("GET", `/api/orders/${o.id}`))));
      setError("");
    } catch (e) { setError(e.message); }
  }, []);
  useEffect(() => { load(); }, [load, refresh]);

  // Ask again every 5 seconds, but only while an order is still moving and the tab is open.
  const moving = orders.some((o) => !OVER.includes(o.status));
  useEffect(() => {
    if (!moving) return;
    const t = setInterval(() => { if (!document.hidden) load(); }, 5000);
    return () => clearInterval(t);
  }, [moving, load]);

  const cancel = async (id) => {
    try { await api("POST", `/api/orders/${id}/cancel`); load(); } catch (e) { setError(e.message); }
  };

  if (!orders.length && !error) return null;
  return (
    <section className="orders" aria-label="Your orders">
      <h2>Orders</h2>
      {error && <p className="error" role="alert">{error}</p>}
      {orders.map((o) => (
        <article key={o.id}>
          <p className="head"><span>#{o.id} {o.restaurant.name}</span><span>{rupees(o.total)}</span></p>
          {o.status === "CANCELLED" ? <p className="muted">Cancelled at {time(o.cancelled_at)}</p> : (
            <ol className="track">
              {o.timeline.map((s) => <li key={s.status} className={s.reached ? "done" : ""} aria-current={s.status === o.status ? "step" : undefined}>{STAGES[s.status]}</li>)}
            </ol>
          )}
          {o.can_cancel && <button className="link" onClick={() => cancel(o.id)}>Cancel order</button>}
        </article>
      ))}
    </section>
  );
}
