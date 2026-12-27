import { useCallback, useEffect, useRef, useState } from "react";
import { api, watchOrders } from "./api.js";
import { STAGES, rupees, time } from "./words.js";

// Live tracking. The server keeps one line open and pushes every status change and the minutes left. The page never asks.
export default function Orders({ refresh, onCount, onMove }) {
  const [orders, setOrders] = useState([]);
  const [error, setError] = useState("");
  const known = useRef({}); // order id -> the last status we showed
  const moved = useRef(onMove); moved.current = onMove;

  const show = useCallback((order) => {
    const before = known.current[order.id];
    known.current[order.id] = order.status;
    setOrders((old) => [order, ...old.filter((o) => o.id !== order.id)].sort((a, b) => b.id - a.id).slice(0, 3));
    if (before && before !== order.status) moved.current?.(order);
  }, []);

  useEffect(() => {
    const line = new AbortController();
    let again;
    const open = async () => {
      let moving = true;
      try {
        await watchOrders((name, data) => { if (name === "order") show(data); if (name === "done") moving = data.moving; }, line.signal);
        setError("");
      } catch (e) {
        if (line.signal.aborted) return;
        if (e.status) moving = false; // the server said no: asking again will not help
        setError(e.message);
      }
      if (moving && !line.signal.aborted) again = setTimeout(open, 3000); // the connection dropped while food is on its way
    };
    open();
    return () => { line.abort(); clearTimeout(again); };
  }, [refresh, show]);
  useEffect(() => { onCount?.(orders.length); }, [orders.length]);

  const cancel = async (id) => {
    try { show(await api("POST", `/api/orders/${id}/cancel`)); } catch (e) { setError(e.message); }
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
          {o.minutes_left > 0 && <p className="left">Arrives in about <b>{o.minutes_left} min</b></p>}
          {o.can_cancel && <button className="link" onClick={() => cancel(o.id)}>Cancel order</button>}
        </article>
      ))}
    </section>
  );
}
