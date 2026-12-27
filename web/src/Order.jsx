import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import gsap from "gsap";
import { ArrowUp, ArrowUpRight, Bike, Check, Mic, RotateCcw, Volume2, VolumeX, Users, X } from "lucide-react";
import { api, sendChat } from "./api.js";
import { canListen, canSpeak, listen, speak } from "./voice.js";
import Genie from "./Genie.jsx";
import Ticket from "./Ticket.jsx";
import Orders from "./Orders.jsx";
import { HostGroup } from "./Group.jsx";
import { Decode, Focus } from "./Words.jsx";

const NEWS = { ACCEPTED: "accepted your order", PREPARING: "is cooking your order", OUT_FOR_DELIVERY: "sent your order", DELIVERED: "delivered your order. Enjoy!" };
const IDEAS = ["Something spicy under ₹300", "Biryani for two", "Kuch meetha chahiye, 150 ke andar"];
let nextId = 1;

export default function Order({ reloadMe, firstWords, onFirstWords }) {
  const [log, setLog] = useState(null); // null while loading
  const [ideas, setIdeas] = useState([]); // for the empty screen: they fit the time, the weather and your rules
  const [tone, setTone] = useState("warm"); // the colour of the whole stage
  const [inside, setInside] = useState(true); // the camera starts close up on the genie, then pulls back
  const [ordersCount, setOrdersCount] = useState(0);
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
  const [friends, setFriends] = useState(false); // "Order with friends" was pressed
  const [hasGroup, setHasGroup] = useState(false); // a shared link exists
  const [placed, setPlaced] = useState(null); // the last order, for the stamped ticket
  const end = useRef(null), box = useRef(null), calm = useRef(0), paper = useRef(null), genie = useRef(null), flight = useRef(null), go = useRef(null), form = useRef(null), stage = useRef(null);
  const view = useRef({ x: 0, y: -0.9, zoom: 5.5, turn: -1.4, hop: 0 });

  const add = (entry) => setLog((old) => [...(old || []), { id: nextId++, ...entry }]);
  const refreshCart = useCallback(() => api("GET", "/api/cart").then(setCart).catch((e) => setNote(e.message)), []);

  useEffect(() => {
    api("GET", "/api/chat").then((chat) => {
      setLog(chat.messages.map((m) => ({ id: nextId++, who: m.role, text: m.content })));
      // Coming back while a preview is waiting: show the ticket with its buttons again.
      if (chat.state === "AWAITING_CONFIRM") api("GET", "/api/cart").then((c) => { setPreview({ total: c.total, restaurant: c.restaurant }); setMood("asking"); setTone("paper"); });
    }).catch((e) => { setLog([]); setNote(e.message); });
    refreshCart();
    return () => clearTimeout(calm.current);
  }, [refreshCart]);
  // Old turns glide up and away, and the newest one takes the stage.
  useEffect(() => { end.current.scrollTo({ top: end.current.scrollHeight, behavior: "smooth" }); }, [log, busy, question]);

  // The bar you typed in lifts off, shrinks, and lands as your message.
  useLayoutEffect(() => {
    if (!flight.current) return;
    const mine = [...end.current.querySelectorAll(".mine")].pop(), from = flight.current;
    flight.current = null;
    if (!mine || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const bar = document.createElement("div"), size = [parseFloat(getComputedStyle(box.current).fontSize), parseFloat(getComputedStyle(mine).fontSize)];
    bar.className = "flying"; bar.setAttribute("aria-hidden", "true"); bar.textContent = mine.textContent; stage.current.append(bar);
    mine.style.opacity = 0;
    const step = { k: 0 }, mix = (a, b) => a + (b - a) * step.k;
    const draw = () => { // the landing place is measured every frame, because the chat is scrolling too
      const to = mine.getBoundingClientRect();
      Object.assign(bar.style, { left: `${mix(from.left, to.left)}px`, top: `${mix(from.top, to.top)}px`, width: `${mix(from.width, to.width)}px`, height: `${mix(from.height, to.height)}px`, fontSize: `${mix(...size)}px` });
      bar.style.setProperty("--k", step.k);
    };
    draw();
    gsap.to(step, { k: 1, duration: 0.75, ease: "expo.inOut", onUpdate: draw, onComplete: () => { mine.style.opacity = ""; bar.remove(); } });
    gsap.from(form.current, { scaleX: 0.86, opacity: 0, duration: 0.6, delay: 0.35, ease: "expo.out", clearProps: "transform,opacity" });
  }, [log]);

  // The whole page takes the colour of the moment.
  useEffect(() => { document.documentElement.dataset.tone = tone; }, [tone]);
  useEffect(() => () => { delete document.documentElement.dataset.tone; }, []);

  // Fetched each time the screen is empty again, because your rules may have changed. If it fails: the old ideas.
  const empty = log?.length === 0;
  useEffect(() => { if (empty) api("GET", "/api/ideas").then((d) => setIdeas(d.ideas)).catch(() => setIdeas(IDEAS)); }, [empty]);

  // Words typed on the start page are sent as the first message.
  useEffect(() => { if (log && firstWords) { onFirstWords(); send(firstWords); } }, [log, firstWords]);

  const send = async (text) => {
    const message = text.trim();
    if (!message || busy) return;
    clearTimeout(calm.current);
    setDraft(""); setNote(""); setQuestion(null); setPreview(null); setBusy(true); setMood("thinking"); setTone("night"); setOpen(false);
    flight.current = form.current?.getBoundingClientRect();
    const from = go.current?.getBoundingClientRect(); // the colour floods out of the button you pressed
    if (from) { stage.current.style.setProperty("--wx", `${from.left + from.width / 2}px`); stage.current.style.setProperty("--wy", `${from.top + from.height / 2}px`); } setPlaced(null);
    add({ who: "user", text: message });
    const before = preview; // kept if Genie only asks a second question, such as "over budget?"
    let after = "idle", said = "", previewed = false, next = "warm";

    // Words arrive one by one and grow one reply. The whole reply follows, and settles it.
    const settle = (text) => setLog((old) => {
      const at = old.findLastIndex((x) => x.typing);
      return at < 0 ? [...old, { id: nextId++, who: "assistant", text, fresh: true, ask: previewed }] : old.map((x, i) => (i === at ? { ...x, text, typing: false } : x));
    });
    const onEvent = (name, data) => {
      if (name === "text_delta") setLog((old) => {
        const at = old.findLastIndex((x) => x.typing);
        return at < 0 ? [...old, { id: nextId++, who: "assistant", text: data.text, length: data.length, typed: true, typing: true }] : old.map((x, i) => (i === at ? { ...x, text: x.text + data.text } : x));
      });
      if (name === "text") { said += data.text + " "; settle(data.text); }
      if (name === "error") { add({ who: "assistant", text: data.message, bad: true }); }
      if (name === "question") { said += data.question; setQuestion(data); settle(data.question); }
      if (name === "tool_start") add({ who: "tool", tool: data.tool, text: data.label, going: true });
      if (name === "tool_end") setLog((old) => {
        const at = old.findLastIndex((x) => x.who === "tool" && x.tool === data.tool && x.going);
        return old.map((x, i) => (i === at ? { ...x, going: false, ok: data.ok, text: data.ok ? x.text : data.label } : x));
      });
      if (name === "cart") setCart(data);
      if (name === "preview") { setPreview(data); after = "asking"; previewed = true; next = "paper"; }
      if (name === "order") { after = "confirmed"; next = "leaf"; setPlaced({ title: data.restaurant.name, total: data.total, items: data.items }); setNewOrders((n) => n + 1); }
      if (name === "done" && data.state === "AWAITING_CONFIRM" && after === "idle") { after = "asking"; next = "alert"; setPreview(before || {}); } // over budget, or a large order
    };
    try {
      await sendChat(message, onEvent);
    } catch (e) { add({ who: "assistant", text: e.message, bad: true }); }
    stage.current?.style.removeProperty("--wx"); stage.current?.style.removeProperty("--wy"); // and the answer floods out of Genie
    setBusy(false); setMood(after); setTone(next);
    if (after === "confirmed") calm.current = setTimeout(() => setMood("idle"), 4500);
    if (aloud && said) speak(said);
    refreshCart(); reloadMe(); // an allergy told in chat may have been saved to the profile
    if (matchMedia("(min-width: 900px)").matches) box.current?.focus();
  };

  // The server pushed a new status: it appears in the chat by itself.
  const news = (order) => { if (NEWS[order.status]) setLog((old) => [...(old || []), { id: nextId++, who: "news", text: `${order.restaurant.name} ${NEWS[order.status]}${order.minutes_left ? `, about ${order.minutes_left} min left` : ""}` }]); };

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
      setPreview(null); setQuestion(null); setMood("idle"); setTone("warm"); setNote("");
    } catch (e) { setNote(e.message); }
  };

  // A friend's dish went in through the normal cart. As after any change, the old preview is gone.
  const friendAdded = (next) => { setCart(next); setPreview(null); setQuestion(null); setMood("idle"); setTone("warm"); setNote(""); };

  const reset = async () => {
    try { await api("DELETE", "/api/chat"); setLog([]); setPreview(null); setQuestion(null); setPlaced(null); setMood("idle"); setTone("warm"); setNote(""); }
    catch (e) { setNote(e.message); }
  };

  const count = cart?.items.reduce((n, i) => n + i.quantity, 0) || 0;
  const askYes = question && preview ? question.question.replace(/\bRs\.? ?(?=\d)/g, "₹") : null; // over budget or a large order
  const hasPaper = count > 0 || Boolean(placed) || ordersCount > 0 || friends || hasGroup;
  const pose = { asking: "idle", confirmed: "cheer" }[mood] || (!busy && draft && mood === "idle" ? "listening" : mood);

  // Where the genie stands: big when the stage is empty, looking over the ticket when there is one.
  const place = useCallback((quick) => {
    const box = paper.current?.getBoundingClientRect(), wide = innerWidth >= 900;
    const goal = !wide ? { x: 0, y: 0.56, zoom: 0.66, turn: 0 }
      : hasPaper && box ? { x: ((box.left + box.width / 2) / innerWidth) * 2 - 1, y: 0.28, zoom: 0.62, turn: -0.12 }
      : { x: 0.5, y: -0.07, zoom: 1, turn: -0.2 };
    gsap.to(view.current, { ...goal, hop: mood === "thinking" ? 1 : 0, duration: quick || matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : view.current.zoom > 3 ? 1.9 : 1.1, ease: "power3.inOut", overwrite: true, onUpdate: () => genie.current?.setView(view.current) });
  }, [hasPaper, mood]);
  useEffect(() => { if (inside) return; place(); const again = () => place(true); addEventListener("resize", again); return () => removeEventListener("resize", again); }, [place, inside]);

  // One turn = what you said, and everything Genie did about it.
  const turns = [];
  for (const m of log || []) { if (m.who === "user" || !turns.length) turns.push([]); turns.at(-1).push(m); }

  return (
    <main ref={stage} className={`order ${hasPaper ? "has-paper" : ""} ${empty ? "is-empty" : ""}`}>
      <div className="wash" key={tone} />
      {busy && <div className="rings" aria-hidden="true"><i /><i /><i /></div>}
      <div className="stand"><Genie food state={pose} onReady={(g) => { genie.current = g; g.setView(view.current); setInside(false); }} /></div>

      <section className="chat" aria-label="Chat with Genie">
        <div className="log" ref={end} role="log" aria-live="polite">
          {empty && (
            <div className="hello">
              <h1><Focus text="What are you hungry for?" /></h1>
              <div className="ideas">{(ordersCount > 0 ? ["My usual", ...ideas] : ideas).map((i) => <button key={i} onClick={() => send(i)}>{i}<ArrowUpRight size={20} aria-hidden="true" /></button>)}</div>
            </div>
          )}
          {turns.map((turn, t) => (
            <div key={turn[0].id} className="turn">
              {turn.map((m, i) => m.who === "tool"
                ? <p key={m.id} className={`did ${busy && t === turns.length - 1 && i === turn.length - 1 ? "now" : ""} ${m.ok === false ? "no" : ""} ${m.going ? "going" : ""}`}>{m.ok === false ? <X size={16} aria-hidden="true" /> : <Check size={16} aria-hidden="true" />}<Decode text={m.text} /></p>
                : m.who === "news" ? <p key={m.id} className="did news"><Bike size={20} aria-hidden="true" /><Decode text={m.text} /></p>
                : m.who === "user" ? <p key={m.id} className="mine">{m.text}</p>
                : <Said key={m.id} {...m} />)}
              {t === turns.length - 1 && busy && turn.at(-1).who === "user" && <p className="did now going"><Decode text="Reading your message" /></p>}
              {t === turns.length - 1 && !busy && question?.options.length > 0 && <div className="ideas">{question.options.map((o) => <button key={o} onClick={() => send(o)}><Option text={o} /></button>)}</div>}
            </div>
          ))}
        </div>
        <p className="error" role="alert">{note}</p>
        <form ref={form} className={`ask ${busy ? "busy" : ""}`} style={{ "--fire": Math.min(1, draft.length / 36) }} onSubmit={(e) => { e.preventDefault(); send(draft); }}>
          <input ref={box} value={draft} maxLength={1000} onChange={(e) => setDraft(e.target.value)} aria-label="Message to Genie" placeholder={hearing ? "Listening" : preview ? "Say yes, or what to change" : "Say what you want"} />
          {canListen && <button type="button" className={`icon ${hearing ? "on" : ""}`} aria-label={hearing ? "Stop listening" : "Speak"} aria-pressed={Boolean(hearing)} onClick={mic} disabled={busy}><Mic size={24} strokeWidth={1.75} /></button>}
          <button ref={go} className="go" aria-label="Send" disabled={busy || !draft.trim()}><ArrowUp size={26} strokeWidth={2} /></button>
        </form>
        <div className="tools">
          <button className="link" onClick={() => { setFriends(true); setOpen(true); }}><Users size={16} />Order with friends</button>
          {canSpeak && <button className="link" aria-pressed={aloud} onClick={() => { if (aloud) speechSynthesis.cancel(); setAloud(!aloud); }}>{aloud ? <Volume2 size={16} /> : <VolumeX size={16} />}{aloud ? "Reading aloud" : "Read aloud"}</button>}
          {log?.length > 0 && <button className="link" onClick={reset} disabled={busy}><RotateCcw size={16} />Clear chat</button>}
        </div>
      </section>

      <button className="peek" onClick={() => setOpen(!open)} aria-expanded={open}>{open ? "Hide ticket" : count ? `Ticket: ${count} ${count === 1 ? "item" : "items"}, ₹${cart.total}` : "Ticket and orders"}</button>
      <aside className={`counter ${open ? "open" : ""}`} aria-label="Ticket and orders">
        <div className="paper" ref={paper}>
          <Ticket cart={cart} placed={placed} waiting={Boolean(preview)} question={askYes} busy={busy} onChange={change}
            onYes={() => send("yes")} onEdit={() => { setOpen(false); box.current?.focus(); }} onPreview={() => send("Show me the order preview")} />
          <HostGroup show={friends} cart={cart} busy={busy} onGroup={setHasGroup} onAdded={friendAdded} />
          <Orders refresh={newOrders} onCount={setOrdersCount} onMove={news} />
        </div>
      </aside>
    </main>
  );
}

// "Fruit Custard at Desi Cafe 55, ₹100, 42 min" becomes the dish on the left, and price and time on the right.
function Option({ text }) {
  const at = text.lastIndexOf(", ₹");
  if (at < 0) return text[0].toUpperCase() + text.slice(1);
  return <><span>{text.slice(0, at)}</span>{" "}<b>{text.slice(at + 2)}</b></>;
}

// One reply. The shorter it is, the bigger it speaks.
function Said({ text, fresh, bad, ask, typed, length }) {
  text = text.replace(/\bRs\.? ?(?=\d)/g, "₹").replace(/\s*\(yes \/ no\)\s*$/i, ""); // the buttons already say yes and no
  let small = [], big = text;
  if (ask) {
    // The ticket already lists the dishes and the total, so the stage shows only what the ticket does not say, and the question.
    const lines = text.split("\n").filter((l, i) => i > 0 && !l.startsWith("- ") && !l.startsWith("Total"));
    big = (lines.pop() || text).replace(/\s*\([^)]*\)\s*$/, ""); small = lines;
  }
  const full = typed ? length : big.length; // while words still arrive, the size already fits the whole reply
  const size = bad ? "m" : full <= 40 ? "xl" : full <= 170 ? "l" : "m";
  return (
    <div className={`said ${fresh ? "fresh" : ""} ${typed ? "typed" : ""} ${bad ? "bad" : ""}`}>
      {fresh && <span className="dots" aria-hidden="true"><i /><i /><i /></span>}
      {small.map((l) => <p key={l} className="m"><Focus text={l} /></p>)}
      <p className={size}><Focus text={big} /></p>
    </div>
  );
}
