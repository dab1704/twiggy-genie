import { useState } from "react";
import { api, setToken } from "./api.js";
import ProfileFields from "./ProfileFields.jsx";

// Guest, log in and sign up: one form with three modes.
export default function Join({ mode, setMode, onReady }) {
  const [profile, setProfile] = useState({ city: "Bengaluru", diet: "veg", allergens: [], budget: 500, address: "" });
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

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

  const title = { guest: "Set the rules, then order", login: "Welcome back", signup: "Create an account" }[mode];
  return (
    <form className="join" onSubmit={submit}>
      <h2>{title}</h2>
      {mode !== "guest" && (
        <>
          <label className="field">Email<input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></label>
          <label className="field">Password<input type="password" minLength={mode === "signup" ? 8 : 1} maxLength={72} required autoComplete={mode === "signup" ? "new-password" : "current-password"} value={password} onChange={(e) => setPassword(e.target.value)} /></label>
        </>
      )}
      {mode !== "login" && <ProfileFields value={profile} onChange={setProfile} withAddress={mode === "signup"} />}
      <p className="error" role="alert">{error}</p>
      <button className="solid wide" disabled={busy}>{busy ? "One moment" : { guest: "Start ordering", login: "Log in", signup: "Create account" }[mode]}</button>
      <p className="swap">
        {mode !== "guest" && <button type="button" className="link" onClick={() => setMode("guest")}>Order as a guest</button>}
        {mode !== "login" && <button type="button" className="link" onClick={() => setMode("login")}>I have an account</button>}
        {mode !== "signup" && <button type="button" className="link" onClick={() => setMode("signup")}>Create an account</button>}
      </p>
    </form>
  );
}
