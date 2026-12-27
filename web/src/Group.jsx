import { useEffect, useState } from "react";
import { api, apiAs } from "./api.js";
import { ALLERGENS, DIETS } from "./words.js";

const KEY = "twiggy-group"; // the link is kept in this browser: the server only keeps its hash
// Read the saved link, if this browser has one.
const readLink = () => { try { return JSON.parse(localStorage.getItem(KEY)); } catch { return null; } };

// The page a friend opens from the link. No login. They can only suggest.
export default function FriendPage({ code }) {
  const [info, setInfo] = useState(null);
  const [me, setMe] = useState({ name: "", diet: "", allergens: [], other: "" });
  const [dishes, setDishes] = useState(null);
  const [sent, setSent] = useState([]);
  const [problem, setProblem] = useState("");
  const path = `/api/group/${encodeURIComponent(code)}`;
  // What this friend cannot eat, including anything typed in "something else".
  const limits = () => ({ diet: me.diet, allergens: [...me.allergens, ...me.other.split(",").map((a) => a.trim()).filter(Boolean)] });
  // apiAs(null, ...) sends no login, even if this browser has one.
  const ask = (method, to, body) => { setProblem(""); return apiAs(null, method, to, body).catch((e) => { setProblem(e.message); return null; }); };

  useEffect(() => { ask("GET", path).then(setInfo); }, [code]);
  // The friend changed their limits.
  const change = (part) => { setMe({ ...me, ...part }); setDishes(null); }; // new limits: the old list no longer counts
  // Fetch the dishes that are fine for this friend and the host.
  const show = async (e) => { e.preventDefault(); const got = await ask("POST", `${path}/menu`, limits()); if (got) setDishes(got.dishes); };
  // Send one dish to the host.
  const suggest = async (dish) => {
    if (await ask("POST", `${path}/suggest`, { ...limits(), name: me.name, dish_id: dish.id })) setSent((old) => [...old, dish.id]);
  };

  return (
    <div className="app">
      <header className="bar"><span className="brand">Twiggy Genie</span></header>
      <main className="page narrow">
        <h1>{info ? info.restaurant : "Order with friends"}</h1>
        {info && <p className="lead">Suggest a dish. Your friend decides and places the order.</p>}
        {info && (
          <form className="rules-form" onSubmit={show}>
            <label className="rule"><span>I am</span><input value={me.name} maxLength={30} required placeholder="your name" aria-label="Your name" onChange={(e) => setMe({ ...me, name: e.target.value })} /></label>
            <fieldset className="rule">
              <legend>I eat</legend>
              <div className="words">
                {Object.entries(DIETS).map(([id, name]) => (
                  <label key={id} className="word pick"><input type="radio" name="diet" required checked={me.diet === id} onChange={() => change({ diet: id })} /><span>{name.toLowerCase().replace("jain", "Jain")}</span></label>
                ))}
              </div>
            </fieldset>
            <fieldset className="rule">
              <legend>Never give me</legend>
              <div className="words">
                {Object.entries(ALLERGENS).map(([id, name]) => (
                  <label key={id} className="word cross"><input type="checkbox" checked={me.allergens.includes(id)} onChange={() => change({ allergens: me.allergens.includes(id) ? me.allergens.filter((a) => a !== id) : [...me.allergens, id] })} /><span>{name.toLowerCase()}</span></label>
                ))}
              </div>
            </fieldset>
            <label className="rule"><span>or</span><input value={me.other} maxLength={40} placeholder="something else" aria-label="Another allergy" onChange={(e) => change({ other: e.target.value })} /></label>
            <div className="row"><button className="main">Show the dishes</button></div>
          </form>
        )}
        <p className="error" role="alert">{problem}</p>
        {dishes?.length === 0 && <p className="muted">There is no dish here that can be suggested.</p>}
        {dishes?.map((d) => (
          <section key={d.id} className="test">
            <div className="test-head">
              <div><h2>{d.name}</h2><p>₹{d.price}</p></div>
              <button className="line" disabled={sent.includes(d.id)} onClick={() => suggest(d)}>{sent.includes(d.id) ? "Sent" : "Suggest"}</button>
            </div>
          </section>
        ))}
      </main>
    </div>
  );
}

// The host's side, next to the ticket: make a link, see suggestions, add or remove them.
export function HostGroup({ show, cart, busy, onGroup, onAdded }) {
  const [group, setGroup] = useState(null);
  const [places, setPlaces] = useState([]);
  const [chosen, setChosen] = useState("");
  const [saved, setSaved] = useState(readLink());
  const [problem, setProblem] = useState("");
  const [working, setWorking] = useState(false);

  // Get the link and suggestions again.
  const load = () => api("GET", "/api/group").then((d) => setGroup(d.group)).catch(() => {});
  useEffect(() => { load(); }, []);
  useEffect(() => { onGroup(Boolean(group)); if (!group) return; const timer = setInterval(load, 5000); return () => clearInterval(timer); }, [group?.id]);
  // With something in the cart, only its restaurant makes sense: one restaurant per cart.
  const inCart = cart?.items.length ? cart.restaurant : null;
  useEffect(() => { if (show && !group && !inCart) api("GET", "/api/restaurants?limit=20&sort=rating").then((d) => setPlaces(d.restaurants)).catch((e) => setProblem(e.message)); }, [show, group?.id, inCart?.id]);

  // Do one button's work, show any error, then reload.
  const run = async (work) => {
    setProblem(""); setWorking(true);
    try { await work(); } catch (e) { setProblem(e.message); }
    await load(); setWorking(false);
  };
  // Make a new link and remember it in this browser.
  const make = () => run(async () => {
    const made = await api("POST", "/api/group", { restaurant_id: inCart?.id || chosen || places[0].id });
    const link = { id: made.id, url: `${location.origin}/#group/${made.code}` };
    try { localStorage.setItem(KEY, JSON.stringify(link)); } catch { /* private browsing */ }
    setSaved(link);
  });
  // Add or remove one suggestion.
  const decide = (id, action) => run(async () => { const after = await api("POST", `/api/group/suggestions/${id}/${action}`); if (action === "add") onAdded(after); });

  if (!show && !group) return null;
  const url = saved && saved.id === group?.id ? saved.url : "";
  return (
    <section className="orders friends" aria-label="Order with friends">
      <h2>Order with friends</h2>
      {!group && (
        <>
          <p>Friends suggest dishes through a link. You choose what goes in the cart.</p>
          {inCart ? <p><b>{inCart.name}</b></p> : (
            <select aria-label="Restaurant" value={chosen} onChange={(e) => setChosen(e.target.value)}>{places.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select>
          )}
          <button className="main" disabled={working || (!inCart && !places.length)} onClick={make}>Make a link</button>
        </>
      )}
      {group && (
        <>
          <p><b>{group.restaurant.name}</b></p>
          {!group.link_open ? <p className="over">The link has expired.</p>
            : url ? (
              <>
                <input readOnly value={url} aria-label="Link for your friends" onFocus={(e) => e.target.select()} />
                <button className="line" onClick={() => navigator.clipboard?.writeText(url)}>Copy link</button>
              </>
            ) : <p>The link was made in another browser.</p>}
          {group.suggestions.length === 0 && <p>No suggestions yet.</p>}
          <ul>
            {group.suggestions.map((s) => (
              <li key={s.id}>
                <span>{s.name}: {s.dish}, ₹{s.price}</span>
                {s.status === "added" ? <b>Added</b> : (
                  <span className="row">
                    <button className="solid" disabled={busy || working} onClick={() => decide(s.id, "add")}>Add</button>
                    <button className="line" disabled={busy || working} onClick={() => decide(s.id, "remove")}>Remove</button>
                  </span>
                )}
              </li>
            ))}
          </ul>
          <div className="row">
            <button className="link" disabled={working} onClick={() => run(() => api("DELETE", "/api/group"))}>Close link</button>
          </div>
        </>
      )}
      {problem && <p className="over">{problem}</p>}
    </section>
  );
}
