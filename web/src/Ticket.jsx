import { Minus, Plus } from "lucide-react";
import { rupees } from "./words.js";
import { Roll } from "./Words.jsx";

// The kitchen ticket: the cart, and the place where the user says yes.
export default function Ticket({ cart, placed, waiting, question, busy, onChange, onYes, onEdit, onPreview }) {
  const empty = !cart?.items.length;
  if (empty && placed) return ( // the order that was just placed, with its stamp
    <section className="ticket done" aria-label="Your order">
      <header><h2>{placed.title}</h2><p>Sent to the kitchen</p></header>
      <ul>{placed.items.map((i) => <li key={i.dish_id}><span className="name">{i.quantity} x {i.name}</span><span className="price">{i.line_total}</span></li>)}</ul>
      <p className="pair total"><span>Total</span><span>{rupees(placed.total)}</span></p>
      <span className="stamp">Confirmed</span>
    </section>
  );
  return (
    <section className={`ticket ${empty ? "blank" : ""}`} key={cart?.restaurant?.id || "empty"} aria-label="Your ticket">
      <header>
        <h2>{cart?.restaurant?.name || "Your ticket"}</h2>
        <p>{empty ? "Nothing here yet" : waiting ? "Waiting for your yes" : "Not ordered yet"}</p>
      </header>
      {!empty && (
        <>
          <ul>
            {cart.items.map((i) => (
              <li key={i.dish_id}>
                <span className="name">{i.name}</span>
                <span className="qty">
                  <button aria-label={`One less ${i.name}`} disabled={busy} onClick={() => onChange(i.dish_id, i.quantity - 1)}><Minus size={14} /></button>
                  <b aria-label={`Quantity ${i.quantity}`}>{i.quantity}</b>
                  <button aria-label={`One more ${i.name}`} disabled={busy || i.quantity >= 10} onClick={() => onChange(i.dish_id, i.quantity + 1)}><Plus size={14} /></button>
                </span>
                <span className="price">{i.line_total}</span>
              </li>
            ))}
          </ul>
          {cart.eta && <p className="pair"><span>Arrives in</span><span>{cart.eta.eta_min} min</span></p>}
          {cart.budget && <p className={`pair ${cart.over_budget ? "over" : ""}`}><span>Your budget</span><span>{cart.budget}</span></p>}
          <p className="pair total"><span>Total</span><span aria-label={rupees(cart.total)}>₹<Roll value={cart.total} /></span></p>
          {cart.problems.map((p, n) => <p key={n} className="over">{p.message}</p>)}
          {question && <p className="over">{question.replace(/\s*\(.*\)$/, "")}</p>}
          <div className="row">
            {waiting
              ? <><button className="main" disabled={busy} onClick={onYes}>{question ? "Yes, order anyway" : "Place order"}</button><button className="line" disabled={busy} onClick={onEdit}>Change</button></>
              : <><button className="main" disabled={busy || cart.problems.length > 0} onClick={onPreview}>Preview order</button><button className="line" disabled={busy} onClick={() => onChange(null, null)}>Empty</button></>}
          </div>
        </>
      )}
      {empty && <p className="hint">Ask Genie for a dish and it will appear on this ticket.</p>}
    </section>
  );
}
