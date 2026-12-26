import { useState } from "react";
import { X } from "lucide-react";
import { api, setToken } from "./api.js";
import ProfileFields from "./ProfileFields.jsx";

// Guest, log in and sign up: one page with three modes.
const MODES = {
  guest: { tab: "Guest", title: "Set your rules", text: "Genie follows them on every order. No account needed.", button: "Start ordering" },
  login: { tab: "Log in", title: "Welcome back", text: "Your rules and orders are where you left them.", button: "Log in" },
  signup: { tab: "Sign up", title: "Keep your rules", text: "An account remembers your address, diet, allergies and orders.", button: "Create account" },
};

export default function Join({ mode, setMode, onReady, onClose, request }) {
  const [profile, setProfile] = useState({ city: "Bengaluru", diet: "veg", allergens: [], budget: 500, address: "" });
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const now = MODES[mode];

  const submit = async (event) => {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      if (mode === "guest") {
        const { city, diet, allergens, budget } = profile;
        setToken((await api("POST", "/api/eval/token", { city, diet, allergens, ...(budget ? { budget } : {}) })).token);
      } else if (mode === "login") {
        setToken((await api("POST", "/api/auth/login", { email, password })).token);
      } else {
        setToken((await api("POST", "/api/auth/signup", { email, password })).token);
        await api("PUT", "/api/me", profile);
      }
      onReady();
    } catch (e) { setError(e.message); setBusy(false); }
  };

  return (
    <div className="join">
      <div className="join-side">
        <div>
          <h2>{now.title}</h2>
          <p>{now.text}</p>
          {mode === "guest" && request && <p className="slip"><span>Your order</span>{request}</p>}
        </div>
        <img src="/assets/genie.webp" alt="" />
      </div>
      <form className="join-form" onSubmit={submit}>
        <div className="join-top">
          <div className="tabs">{Object.entries(MODES).map(([id, m]) => <button key={id} type="button" aria-pressed={mode === id} onClick={() => { setMode(id); setError(""); }}>{m.tab}</button>)}</div>
          <button type="button" className="icon" aria-label="Close" onClick={onClose}><X size={24} strokeWidth={1.75} /></button>
        </div>
        <div className="join-body">
          {mode !== "guest" && (
            <div className="rules-form">
              <label className="rule"><span>Email</span><input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
              <label className="rule"><span>Password</span><input type="password" minLength={mode === "signup" ? 8 : 1} maxLength={72} required autoComplete={mode === "signup" ? "new-password" : "current-password"} placeholder={mode === "signup" ? "8 letters or more" : ""} value={password} onChange={(e) => setPassword(e.target.value)} /></label>
            </div>
          )}
          {mode !== "login" && <ProfileFields value={profile} onChange={setProfile} withAddress={mode === "signup"} />}
          <p className="error" role="alert">{error}</p>
          <button className="solid big" disabled={busy}>{busy ? "One moment" : now.button}</button>
        </div>
      </form>
    </div>
  );
}
