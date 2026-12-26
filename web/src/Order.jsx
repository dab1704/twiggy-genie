import { useCallback, useEffect, useRef, useState } from "react";
import { Check, Loader2, Mic, RotateCcw, SendHorizontal, Volume2, VolumeX, X } from "lucide-react";
import { api, sendChat } from "./api.js";
import { canListen, canSpeak, listen, speak } from "./voice.js";
import Genie from "./Genie.jsx";
import Ticket from "./Ticket.jsx";
import Orders from "./Orders.jsx";

const IDEAS = ["Something spicy under ₹300", "Biryani for two", "Kuch meetha chahiye, 150 ke andar"];
let nextId = 1;

export default function Order({ reloadMe, firstWords, onFirstWords }) {
  const [log, setLog] = useState(null); // null while loading
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [cart, setCart] = useState(null);
  const [preview, setPreview] = useState(null); // set while Genie waits for a yes
  const [question, setQuestion] = useState(null); // {question, options} from Genie
  const [mood, setMood] = useState("idle");
  const [hearing, setHearing] = useState(null);
  const [aloud, setAloud] = useState(false);
  const [note, setNote] = useState("");
  const [open, setOpen] = useState(false); // the ticket on a phone
  const [newOrders, setNewOrders] = useState(0);
  const [placed, setPlaced] = useState(null); // the last order, for the stamped ticket
  const end = useRef(null), box = useRef(null), calm = useRef(0);

  const add = (entry) => setLog((old) => [...(old || []), { id: nextId++, ...entry }]);
  const refreshCart = useCallback(() => api("GET", "/api/cart").then(setCart).catch((e) => setNote(e.message)), []);

  useEffect(() => {
    api("GET", "/api/chat").then((chat) => {
      setLog(chat.messages.map((m) => ({ id: nextId++, who: m.role, text: m.content })));
      // Coming back while a preview is waiting: show the ticket with its buttons again.
      if (chat.state === "AWAITING_CONFIRM") api("GET", "/api/cart").then((c) => { setPreview({ total: c.total, restaurant: c.restaurant }); setMood("asking"); });
    }).catch((e) => { setLog([]); setNote(e.message); });
    refreshCart();
    return () => clearTimeout(calm.current);
  }, [refreshCart]);
  useEffect(() => { end.current.scrollTop = end.current.scrollHeight; }, [log, busy, question]);

  // Words typed on the start page are sent as the first message.
  useEffect(() => { if (log && firstWords) { onFirstWords(); send(firstWords); } }, [log, firstWords]);

  const send = async (text) => {
    const message = text.trim();
    if (!message || busy) return;
    clearTimeout(calm.current);
    setDraft(""); setNote(""); setQuestion(null); setPreview(null); setBusy(true); setMood("thinking"); setOpen(false);
    add({ who: "user", text: message });
    const before = preview; // kept if Genie only asks a second question, such as "over budget?"
    let after = "idle", said = "";

    const onEvent = (name, data) => {
      if (name === "text") { said += data.text + " "; add({ who: "assistant", text: data.text, fresh: true }); }
      if (name === "error") { add({ who: "assistant", text: data.message, bad: true }); }
      if (name === "question") { said += data.question; setQuestion(data); add({ who: "assistant", text: data.question, fresh: true }); }
      if (name === "tool_start") add({ who: "tool", tool: data.tool, text: data.label, going: true });
      if (name === "tool_end") setLog((old) => {
        const at = old.findLastIndex((x) => x.who === "tool" && x.tool === data.tool && x.going);
        return old.map((x, i) => (i === at ? { ...x, going: false, ok: data.ok, text: data.ok ? x.text : data.label } : x));
      });
      if (name === "cart") setCart(data);
      if (name === "preview") { setPreview(data); after = "asking"; }
      if (name === "order") { after = "confirmed"; setPlaced({ title: data.restaurant.name, total: data.total, items: data.items }); setNewOrders((n) => n + 1); }
      if (name === "done" && data.state === "AWAITING_CONFIRM" && after === "idle") { after = "asking"; setPreview(before || {}); }
    };
    try {
      await sendChat(message, onEvent);
    } catch (e) { add({ who: "assistant", text: e.message, bad: true }); }
    setBusy(false); setMood(after);
    if (after === "confirmed") calm.current = setTimeout(() => setMood("idle"), 4500);
    if (aloud && said) speak(said);
    refreshCart(); reloadMe(); // an allergy told in chat may have been saved to the profile
    if (matchMedia("(min-width: 900px)").matches) box.current?.focus();
  };

  const mic = () => {
    if (hearing) { hearing(); return; }
    setNote(""); setMood("listening");
    const stop = listen({
      onText: (text, final) => { setDraft(text); if (final) send(text); },
      onEnd: (problem) => { setHearing(null); if (problem) setNote(problem); setMood((m) => (m === "listening" ? "idle" : m)); },
    });
    setHearing(() => stop);
  };

  const change = async (dish, quantity) => {
    try {
      setCart(quantity === null ? await api("DELETE", "/api/cart") : await api("PUT", `/api/cart/items/${dish}`, { quantity }));
      setPreview(null); setQuestion(null); setMood("idle"); setNote("");
    } catch (e) { setNote(e.message); }
  };

  const reset = async () => {
    try { await api("DELETE", "/api/chat"); setLog([]); setPreview(null); setQuestion(null); setMood("idle"); setNote(""); }
    catch (e) { setNote(e.message); }
  };

  const typing = !busy && draft && mood === "idle" ? "listening" : mood;
  const slip = mood === "confirmed" && placed ? placed : { title: (preview?.restaurant || cart?.restaurant)?.name || "Your order", total: preview?.total ?? (cart?.total || null), items: cart?.items };
  const count = cart?.items.reduce((n, i) => n + i.quantity, 0) || 0;
  const askYes = question && preview ? question.question : null; // over budget or a large order

  return (
    <main className="order">
      <section className="chat" aria-label="Chat with Genie">
        <div className="log" ref={end} role="log" aria-live="polite">
          {log?.length === 0 && (
            <div className="hello">
              <h1>What are you hungry for?</h1>
              <div className="ideas">{IDEAS.map((i) => <button key={i} className="line" onClick={() => send(i)}>{i}</button>)}</div>
            </div>
          )}
          {log?.map((m) => m.who === "tool"
            ? <p key={m.id} className={`did ${m.ok === false ? "no" : ""}`}>{m.going ? <Loader2 size={16} className="turn" aria-hidden="true" /> : m.ok === false ? <X size={16} aria-hidden="true" /> : <Check size={16} aria-hidden="true" />}{m.text}</p>
            : <p key={m.id} className={`${m.who === "user" ? "mine" : "said"} ${m.bad ? "bad" : ""}`}>{m.fresh ? <Reveal text={m.text} /> : m.text}</p>)}
          {question?.options.length > 0 && !busy && <div className="ideas">{question.options.map((o) => <button key={o} className="line" onClick={() => send(o)}>{o[0].toUpperCase() + o.slice(1)}</button>)}</div>}
        </div>
        <p className="error" role="alert">{note}</p>
        <form className="ask" onSubmit={(e) => { e.preventDefault(); send(draft); }}>
          <input ref={box} value={draft} maxLength={1000} onChange={(e) => setDraft(e.target.value)} aria-label="Message to Genie" placeholder={hearing ? "Listening" : preview ? "Say yes, or what to change" : "Ask for food"} />
          {canListen && <button type="button" className={`icon ${hearing ? "on" : ""}`} aria-label={hearing ? "Stop listening" : "Speak"} aria-pressed={Boolean(hearing)} onClick={mic} disabled={busy}><Mic size={20} strokeWidth={1.75} /></button>}
          <button className="icon" aria-label="Send" disabled={busy || !draft.trim()}><SendHorizontal size={20} strokeWidth={1.75} /></button>
        </form>
        <div className="tools">
          {canSpeak && <button className="link" aria-pressed={aloud} onClick={() => { if (aloud) speechSynthesis.cancel(); setAloud(!aloud); }}>{aloud ? <Volume2 size={16} /> : <VolumeX size={16} />}{aloud ? "Reading aloud" : "Read aloud"}</button>}
          {log?.length > 0 && <button className="link" onClick={reset} disabled={busy}><RotateCcw size={16} />Clear chat</button>}
        </div>
      </section>

      <div className="stand"><Genie state={typing} ticket={slip} /></div>
      <button className="peek" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? "Hide ticket" : count ? `Ticket: ${count} ${count === 1 ? "item" : "items"}, ₹${cart.total}` : "Ticket and orders"}</button>
      <aside className={`counter ${open ? "open" : ""}`} aria-label="Ticket and orders">
        <Ticket cart={cart} waiting={Boolean(preview)} question={askYes} busy={busy} onChange={change}
          onYes={() => send("yes")} onEdit={() => { setOpen(false); box.current?.focus(); }} onPreview={() => send("Show me the order preview")} />
        <Orders refresh={newOrders} />
      </aside>
    </main>
  );
}

// Shows a new reply word by word, so it is easy to follow.
function Reveal({ text }) {
  const words = text.split(/(\s+)/);
  const [n, setN] = useState(() => (matchMedia("(prefers-reduced-motion: reduce)").matches ? words.length : 2));
  useEffect(() => {
    if (n >= words.length) return;
    const t = setTimeout(() => setN(n + 2), 28);
    return () => clearTimeout(t);
  }, [n, words.length]);
  // The rest is already there but invisible, so the page does not jump.
  return <><span aria-hidden="true">{words.slice(0, n).join("")}<span style={{ visibility: "hidden" }}>{words.slice(n).join("")}</span></span><span className="sr">{text}</span></>;
}
