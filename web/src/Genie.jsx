import { useEffect, useRef, useState } from "react";

// The 3D genie. It loads after the page is usable, so nobody waits for it.
// The start page passes onReady, and then moves the genie itself while the visitor scrolls.
export default function Genie({ state = "idle", ticket, onReady, food, className = "" }) {
  const canvas = useRef(null);
  const genie = useRef(null);
  const latest = useRef({ state, ticket });
  latest.current = { state, ticket };
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let stopped = false;
    Promise.all([import("three"), import("./genie3d.js")]).then(([THREE, { createGenie }]) => {
      if (stopped) return;
      const made = createGenie(THREE, canvas.current, { food });
      if (!made) return; // no 3D in this browser: the page still works
      genie.current = made;
      if (latest.current.ticket) made.setTicket(latest.current.ticket);
      if (latest.current.state !== "idle") made.setState(latest.current.state);
      onReady?.(made);
      setReady(true);
    }).catch((error) => console.warn("The 3D genie could not load:", error.message));
    return () => { stopped = true; genie.current?.destroy(); genie.current = null; };
  }, []);

  useEffect(() => { if (ticket) genie.current?.setTicket(ticket); }, [ticket?.title, ticket?.total, ticket?.items]);
  useEffect(() => { genie.current?.setState(state); }, [state]);

  // Until the 3D is ready, or if this browser has none, a still picture stands in.
  return (
    <div className={`genie ${ready ? "ready" : ""} ${className}`} role="img" aria-label="Genie, a friendly steel tiffin box">
      <img src="/assets/genie.webp" alt="" />
      <canvas ref={canvas} />
    </div>
  );
}
