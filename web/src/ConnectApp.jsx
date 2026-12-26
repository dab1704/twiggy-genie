import { useEffect, useState } from "react";
import { api } from "./api.js";

const day = (iso) => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short" });

// Keys for outside AI apps. Such a key can fill the cart, but it can never approve an order.
export default function ConnectApp() {
  const [keys, setKeys] = useState(null); // null: still loading, or this server does not have the feature
  const [fresh, setFresh] = useState(""); // shown once, right after it is made
  const [note, setNote] = useState("");

  const load = () => api("GET", "/api/agent-tokens").then((d) => setKeys(Array.isArray(d.tokens) ? d.tokens : null)).catch(() => setKeys(null));
  useEffect(() => { load(); }, []);
  if (!keys) return null;

  const make = async () => { try { setNote(""); setFresh((await api("POST", "/api/agent-tokens")).token); load(); } catch (e) { setNote(e.message); } };
  const remove = async (id) => { try { await api("DELETE", `/api/agent-tokens/${id}`); setFresh(""); load(); } catch (e) { setNote(e.message); } };
  const copy = () => navigator.clipboard.writeText(fresh).then(() => setNote("Copied."), () => setNote("Could not copy. Select the key and copy it yourself."));

  return (
    <section className="connect">
      <h2>Connect an AI app</h2>
      <p className="muted">Give an app like Claude this address and a key. It can fill your cart, but every order waits for your approval here.</p>
      <code>{location.origin}/mcp</code>
      {fresh && <div className="slip key"><span>Your key, shown only once</span><p>{fresh}</p><button className="line" onClick={copy}>Copy key</button></div>}
      {keys.map((k) => <p key={k.id} className="pair"><span>Key made on {day(k.created_at)}, works until {day(k.expires_at)}</span><button className="link" onClick={() => remove(k.id)}>Remove</button></p>)}
      <button className="line" onClick={make}>Make a key</button>
      <p role="status">{note}</p>
    </section>
  );
}
