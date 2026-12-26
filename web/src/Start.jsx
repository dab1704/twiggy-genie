import { useEffect, useRef, useState } from "react";
import { Check } from "lucide-react";
import gsap from "gsap";
import { useGSAP } from "@gsap/react";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { SplitText } from "gsap/SplitText";
import Lenis from "lenis";
import Genie from "./Genie.jsx";
import Join from "./Join.jsx";

gsap.registerPlugin(useGSAP, ScrollTrigger, SplitText);

const TOOLS = [
  ["search_restaurants", "Find dishes that fit your rules"], ["add_dietary_limits", "Make your rules stricter, never looser"], ["get_menu", "Read one menu"], ["add_to_cart", "Put a dish on the ticket"],
  ["update_cart_item", "Change how many"], ["view_cart", "Check the ticket"], ["preview_order", "Show it to you and get an id"],
  ["place_order", "Needs that id, and your yes"], ["track_order", "See where it is"], ["cancel_order", "Stop it early"],
];

// A real dish at its real price, from the dataset.
const SAMPLE = { title: "Chaat Hub 1", total: 343, items: [{ quantity: 1, name: "Mysore Masala Dosa", line_total: 343 }] };

export default function Start({ onReady }) {
  const page = useRef(null), dialog = useRef(null), genie = useRef(null), pose = useRef(null);
  const [mode, setMode] = useState("guest");
  const [words, setWords] = useState("Something spicy under ₹300, no peanuts");
  const [request, setRequest] = useState(""); // what to send once the visitor is in
  const open = (next, words = "") => { setRequest(words); setMode(next); dialog.current.showModal(); };

  // The scroll story. One timeline, tied to the scroll position: 0 is the top, 152 is the end.
  useGSAP(() => {
    const media = gsap.matchMedia();
    media.add({ motion: "(prefers-reduced-motion: no-preference)", wide: "(min-width: 900px)" }, ({ conditions: { motion, wide } }) => {
      if (!motion) return; // calm version: the same words, stacked, with a still genie
      const story = page.current.querySelector(".story");
      story.classList.add("live");

      const lenis = new Lenis({ lerp: 0.11 });
      const tick = (time) => lenis.raf(time * 1000);
      lenis.on("scroll", ScrollTrigger.update); gsap.ticker.add(tick); gsap.ticker.lagSmoothing(0);

      // Where the genie and the vada pav stand. On a phone they stay in the middle, below the words.
      const spot = wide
        ? { ask: { x: 0.52, y: -0.02, zoom: 1.08 }, open: { x: -0.44, y: -0.05, zoom: 0.94 }, away: { x: -1.7, y: 0 }, block: { x: 0.44, y: -0.1, zoom: 1.12 }, yes: { x: -0.46, y: 0, zoom: 1.2 }, pav: { x: 0.36, y: -0.06, zoom: 0.94 } }
        : { ask: { x: 0, y: -0.6, zoom: 0.84 }, open: { x: 0, y: -0.38, zoom: 1 }, away: { x: -3, y: -0.38 }, block: { x: -0.1, y: -0.38, zoom: 1.32 }, yes: { x: 0.12, y: -0.38, zoom: 1.32 }, pav: { x: 0, y: -0.47, zoom: 0.98 } };
      const p = { ...spot.ask, turn: -0.25 * wide, apart: 0, peanut: 0, hop: 1 };
      const pav = { ...spot.pav, show: 0, apart: 0, aside: 0, pouring: 0, turn: -0.35 };
      let shown = "";
      const line = gsap.timeline({
        defaults: { ease: "power2.inOut" },
        scrollTrigger: { trigger: story, start: "top top", end: "bottom bottom", scrub: 0.5 },
      });
      const bar = page.current.querySelector(".top"), over = { story: false, kitchen: false, last: false };
      const dark = (part, on) => {
        over[part] = on; bar.classList.toggle("on-light", over.last || (over.story && !over.kitchen));
        bar.classList.toggle("on-kitchen", over.kitchen); bar.classList.toggle("on-last", over.last); // a solid bar over normal content
      };
      const place = () => {
        const t = line.time();
        dark("story", t > 127);
        const g = genie.current; if (!g) return;
        g.setView({ ...p, pav }); g.setApart(p.apart);
        const state = t < 103 ? "idle" : t < 121 ? "block" : t < 128 ? "idle" : t < 140 ? "asking" : "confirmed";
        if (state !== shown) { shown = state; g.setState(state); }
      };
      pose.current = place;
      line.eventCallback("onUpdate", place);

      // Headlines come into focus word by word, then the text under them follows.
      const heads = SplitText.create(".story h2", { type: "words" });
      const enter = (name, at) => {
        line.fromTo(`.${name} > *`, { autoAlpha: 0 }, { autoAlpha: 1, duration: 1 }, at)
          .fromTo(`.${name} h2 > *`, { y: 60, scale: 0.92, opacity: 0, filter: "blur(16px)" }, { y: 0, scale: 1, opacity: 1, filter: "blur(0px)", duration: 6, stagger: 0.7, ease: "power3.out" }, at)
          .fromTo(`.${name} > :not(h2, svg)`, { y: 50, opacity: 0 }, { y: 0, opacity: 1, duration: 6, stagger: 1.2, ease: "power3.out" }, at + 2);
      };
      const leave = (name, at) => line.to(`.${name} > *`, { y: -70, autoAlpha: 0, duration: 5, stagger: 0.6, ease: "power2.in" }, at);
      const flood = (colour, at) => line.fromTo(`.flood-${colour}`, { scale: 0 }, { scale: 1, duration: 12, ease: "power2.in" }, at);
      const stamp = (where, at) => line.fromTo(`${where} .mark`, { scale: 1.25, rotation: 1, autoAlpha: 0 }, { scale: 1, rotation: -6, autoAlpha: 1, duration: 1.6, ease: "power4.in" }, at);
      line.to({}, { duration: 152 }, 0);

      // 1. The dishes hop around the genie, then jump into the open tins.
      leave("say", 8);
      line.to(p, { ...spot.open, turn: 0.22, apart: 1, duration: 16 }, 6).to(p, { hop: 0, duration: 14, ease: "power1.in" }, 12);
      enter("suggest", 13); leave("suggest", 42);
      // 2. The vada pav comes apart, chutney pours in, and it closes again.
      line.to(p, { apart: 0, duration: 6 }, 36).to(p, { ...spot.away, duration: 12, ease: "power2.in" }, 39);
      flood("green", 40);
      line.to(pav, { show: 1, duration: 13, ease: "power3.out" }, 46).to(pav, { apart: 1, duration: 14 }, 56).to(pav, { turn: 0.25, duration: 40, ease: "none" }, 50).to(pav, { aside: 1, duration: 7 }, 68)
        .to(pav, { pouring: 1, duration: 13, ease: "none" }, 72).to(pav, { aside: 0, duration: 6 }, 82).to(pav, { apart: 0, duration: 7, ease: "power3.inOut" }, 85);
      enter("layers", 47);
      line.fromTo(".layers li", { x: -24, autoAlpha: 0 }, { x: 0, autoAlpha: 1, duration: 4, stagger: 5, ease: "power3.out" }, 57);
      leave("layers", 94);
      // 3. A peanut tries to get in.
      flood("red", 91);
      line.to(pav, { show: 0, duration: 10, ease: "power2.in" }, 91).set(p, { x: wide ? 1.7 : 3, zoom: spot.block.zoom, y: spot.block.y }, 91).to(p, { ...spot.block, turn: -0.28, duration: 10, ease: "power3.out" }, 93);
      enter("check", 98);
      line.to(p, { peanut: 0.5, duration: 10, ease: "power1.in" }, 97).to(p, { peanut: 1, duration: 9, ease: "power1.out" }, 108.5); // flies in, held for a moment, thrown out
      stamp(".check", 107); leave("check", 122);
      // 4. The ticket, the yes, and the stamp.
      flood("paper", 119);
      line.to(p, { ...spot.yes, turn: 0.18, duration: 12 }, 119);
      enter("yes", 126);
      line.fromTo(".orbit circle:first-child", { strokeDashoffset: 1000 }, { strokeDashoffset: 0, duration: 20, ease: "power1.inOut" }, 128)
        .fromTo(".orbit .spark", { strokeDashoffset: 30 }, { strokeDashoffset: -970, duration: 20, ease: "power1.inOut" }, 128); // a white-hot point leads the line
      place();

      // The headline rises into place once, when the page opens.
      const split = SplitText.create(".say h1", { type: "lines", mask: "lines" });
      gsap.from(split.lines, { yPercent: 105, duration: 1.1, stagger: 0.09, ease: "expo.out", delay: 0.1 });

      for (const part of ["kitchen", "last"]) ScrollTrigger.create({ trigger: `.${part}`, start: "top 36px", end: "bottom 36px", onToggle: (self) => dark(part, self.isActive) });

      // The tickets slide along their rail as the visitor scrolls past.
      const track = page.current.querySelector(".slips");
      gsap.fromTo(track, { x: () => innerWidth * 0.12 }, { x: () => Math.min(0, innerWidth - track.scrollWidth - 24), ease: "none", scrollTrigger: { trigger: ".kitchen", start: "top bottom", end: "bottom top", scrub: 0.5, invalidateOnRefresh: true } });

      return () => { bar.classList.remove("on-light", "on-kitchen", "on-last"); split.revert(); heads.revert(); lenis.destroy(); gsap.ticker.remove(tick); story.classList.remove("live"); pose.current = null; };
    });
  }, { scope: page });

  return (
    <div className="start" ref={page}>
      <header className="top">
        <span className="brand">Twiggy Genie</span>
        <span className="row"><button className="link" onClick={() => open("login")}>Log in</button><button className="solid" onClick={() => open("guest")}>Order as a guest</button></span>
      </header>

      <div className="story">
        <div className="stage">
          <div className="flood flood-green" /><div className="flood flood-red" /><div className="flood flood-paper" />
          <section className="scene say">
            <h1>Say what <br />you want <br />to eat</h1>
            <p>Genie finds it, checks it against your diet, allergies and budget, and orders only after you say yes.</p>
            <form className="wish" onSubmit={(e) => { e.preventDefault(); open("guest", words.trim()); }}>
              <input value={words} maxLength={300} aria-label="What do you want to eat?" onChange={(e) => setWords(e.target.value)} onFocus={(e) => e.target.select()} />
              <button className="solid">Ask Genie</button>
            </form>
          </section>
          <section className="scene suggest">
            <h2>Genie finds it</h2>
            <p>It looks through 120 restaurants and 3,000 dishes, and fills your ticket. Only you can order.</p>
          </section>
          <section className="scene layers">
            <h2>Every layer checked</h2>
            <ul>{["Fits your diet", "Clear of your allergies", "Inside your budget", "Kitchen is open"].map((r) => <li key={r}><Check size={24} strokeWidth={2} aria-hidden="true" />{r}</li>)}</ul>
          </section>
          <section className="scene check">
            <h2>No peanuts. <br />No exceptions.</h2>
            <p>Say you are allergic, and the server blocks it. The rule is code, so the AI cannot be talked out of it.</p>
            <span className="mark">Refused</span>
          </section>
          <section className="scene yes">
            <svg className="orbit" viewBox="0 0 100 100" aria-hidden="true"><circle cx="50" cy="50" r="48" pathLength="1000" /><circle cx="50" cy="50" r="48" pathLength="1000" className="spark" /></svg>
            <h2>Nothing moves until you say yes</h2>
            <p>You see the ticket first. Change one thing, and Genie asks again.</p>
          </section>
          <Genie food ticket={SAMPLE} onReady={(g) => { genie.current = g; pose.current?.(); }} />
        </div>
      </div>

      <section className="kitchen">
        <h2>Or bring your own AI</h2>
        <p>Claude, Cursor or any app that speaks MCP can use the same kitchen, with the same rules.</p>
        <code>{location.origin}/mcp</code>
        <div className="rail"><ul className="slips">{TOOLS.map(([name, what]) => <li key={name}><b>{name}</b><span>{what}</span></li>)}</ul></div>
      </section>

      <section className="last">
        <LateGenie />
        <h2>Hungry?</h2>
        <button className="solid big" onClick={() => open("guest")}>Order as a guest</button>
        <p className="fine">A demo with sample restaurants. No real food is delivered, and the allergy data is not for real medical decisions.</p>
      </section>

      <dialog ref={dialog} className="sheet" aria-label="Start ordering">
        <Join mode={mode} setMode={setMode} request={request} onClose={() => dialog.current.close()} onReady={() => onReady(mode === "guest" ? request : "")} />
      </dialog>
    </div>
  );
}

// The genie comes back at the end. It is only built when the visitor gets close.
function LateGenie() {
  const box = useRef(null);
  const [near, setNear] = useState(false);
  useEffect(() => {
    const eye = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setNear(true); eye.disconnect(); } }, { rootMargin: "300px" });
    eye.observe(box.current);
    return () => eye.disconnect();
  }, []);
  return <div className="end-genie" ref={box}>{near && <Genie />}</div>;
}
