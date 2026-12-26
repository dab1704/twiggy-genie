import { useEffect, useState } from "react";

// A sentence whose words come into focus one after another. The full text is on the page from the start.
export function Focus({ text }) {
  let n = 0;
  return text.split(/(\s+)/).map((word, i) => (word.trim() ? <span key={i} className="w" style={{ "--i": Math.min(n++, 40) }}>{word}</span> : word));
}

// A label that decodes from kitchen-printer noise into words.
const NOISE = "#%&*+=<>/0123456789";
export function Decode({ text }) {
  const [shown, setShown] = useState(text);
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) { setShown(text); return; }
    let step = 0;
    const timer = setInterval(() => {
      step += 1.4;
      setShown([...text].map((c, i) => (i < step || c === " " ? c : i < step + 7 ? NOISE[Math.floor(Math.random() * NOISE.length)] : "\u00a0")).join(""));
      if (step >= text.length) clearInterval(timer);
    }, 28);
    return () => clearInterval(timer);
  }, [text]);
  return <><span aria-hidden="true">{shown}</span><span className="sr">{text}</span></>;
}

// A price that rolls to its new value.
export function Roll({ value }) {
  const [now, setNow] = useState(value);
  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) { setNow(value); return; }
    const from = now, start = performance.now();
    let frame = requestAnimationFrame(function step(t) {
      const k = Math.min(1, (t - start) / 520);
      setNow(Math.round(from + (value - from) * (1 - (1 - k) ** 4)));
      if (k < 1) frame = requestAnimationFrame(step);
    });
    return () => cancelAnimationFrame(frame);
  }, [value]);
  return now.toLocaleString("en-IN");
}
