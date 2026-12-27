import { useCallback, useEffect, useState } from "react";
import { FlaskConical, LogOut, UtensilsCrossed, UserRound } from "lucide-react";
import { api, hasToken, setToken } from "./api.js";
import { profileLine } from "./words.js";
import Start from "./Start.jsx";
import Order from "./Order.jsx";
import Lab from "./Lab.jsx";
import Profile from "./Profile.jsx";
import Approve from "./Approve.jsx";
import FriendPage from "./Group.jsx";

const PAGES = { order: Order, lab: Lab, profile: Profile };
// #approve/ID is the link an outside AI app gives to its user. #group/CODE is the link a host gives to friends.
const pageFromUrl = () => { const name = location.hash.slice(1); return PAGES[name] || name.startsWith("approve/") || name.startsWith("group/") ? name : "order"; };

export default function App() {
  const [signedIn, setSignedIn] = useState(hasToken());
  const [page, setPage] = useState(pageFromUrl());
  const [me, setMe] = useState(null);
  const [problem, setProblem] = useState("");
  const [firstWords, setFirstWords] = useState(""); // typed on the start page

  useEffect(() => {
    const change = () => setPage(pageFromUrl());
    const out = () => { setSignedIn(false); setMe(null); };
    addEventListener("hashchange", change); addEventListener("signed-out", out);
    return () => { removeEventListener("hashchange", change); removeEventListener("signed-out", out); };
  }, []);

  const loadMe = useCallback(() => {
    setProblem("");
    return api("GET", "/api/me").then(setMe).catch((e) => { if (e.status !== 401) setProblem(e.message); });
  }, []);
  useEffect(() => { if (signedIn) loadMe(); }, [signedIn, loadMe]);

  if (page.startsWith("group/")) return <FriendPage key={page} code={page.slice(6)} />; // no login needed
  if (!signedIn) return <Start onReady={(words) => { setFirstWords(words || ""); if (!page.startsWith("approve/")) location.hash = "order"; scrollTo(0, 0); setSignedIn(true); }} />;
  if (!me) return (
    <main className="wait"><p role="status">{problem || "Opening the kitchen"}</p>{problem && <button className="line" onClick={loadMe}>Try again</button>}</main>
  );

  const approvalId = page.startsWith("approve/") ? page.slice(8) : null;
  const Page = approvalId ? Approve : me.city && me.address ? PAGES[page] : Profile; // no address yet: ask for it first
  const link = (id, Icon, name) => <a href={`#${id}`} aria-current={page === id ? "page" : undefined}><Icon size={18} strokeWidth={1.75} aria-hidden="true" /><span>{name}</span></a>;
  return (
    <div className="app">
      <header className="bar">
        <a className="brand" href="#order">Twiggy Genie</a>
        <nav aria-label="Pages">{link("order", UtensilsCrossed, "Order")}{link("lab", FlaskConical, "Safety Lab")}{link("profile", UserRound, "Profile")}</nav>
        <a className="rules" href="#profile" title="Your rules">{profileLine(me)}</a>
        <button className="icon" aria-label="Log out" onClick={() => { setToken(null); setSignedIn(false); setMe(null); scrollTo(0, 0); }}><LogOut size={18} strokeWidth={1.75} /></button>
      </header>
      <Page approvalId={approvalId} me={me} setMe={setMe} reloadMe={loadMe} firstWords={firstWords} onFirstWords={() => setFirstWords("")} />
    </div>
  );
}
