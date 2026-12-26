import { useState } from "react";
import { api } from "./api.js";
import ConnectApp from "./ConnectApp.jsx";
import ProfileFields from "./ProfileFields.jsx";

export default function Profile({ me, setMe }) {
  const [value, setValue] = useState({ city: me.city, address: me.address, diet: me.diet, allergens: me.allergens || [], budget: me.budget });
  const [note, setNote] = useState({ text: "", bad: false });

  const save = async (event) => {
    event.preventDefault();
    try {
      const saved = await api("PUT", "/api/me", value);
      setMe(saved);
      setNote({ text: "Saved. Genie follows these rules from now on.", bad: false });
    } catch (e) { setNote({ text: e.message, bad: true }); }
  };

  return (
    <main className="page rules-page">
      <div><h1>Your rules</h1>
      <p className="lead">The server checks these on every dish and every order. The AI can make them stricter, never looser.</p></div>
      <div><form onSubmit={save}>
        <ProfileFields value={value} onChange={(v) => { setValue(v); setNote({ text: "", bad: false }); }} withAddress />
        <p className={note.bad ? "error" : "good"} role="status">{note.text}</p>
        <div className="row"><button className="main">Save</button>{me.address && <a className="line" href="#order">Back to ordering</a>}</div>
      </form>
      <ConnectApp /></div>
    </main>
  );
}
