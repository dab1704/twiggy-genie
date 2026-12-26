// Speaking and listening, using what the browser already has. No extra service.
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
export const canListen = Boolean(Recognition);
export const canSpeak = "speechSynthesis" in window;

export function listen({ onText, onEnd }) {
  const ear = new Recognition();
  ear.lang = "en-IN";
  ear.interimResults = true;
  ear.onresult = (e) => onText([...e.results].map((r) => r[0].transcript).join(""), e.results[e.results.length - 1].isFinal);
  ear.onerror = (e) => onEnd(e.error === "not-allowed" ? "Allow the microphone to speak to Genie." : "");
  ear.onend = () => onEnd("");
  ear.start();
  return () => ear.abort();
}

export function speak(text) {
  speechSynthesis.cancel();
  const words = new SpeechSynthesisUtterance(text.replace(/(?:₹|\bRs\.? ?)([\d,]+)/g, "$1 rupees").replace(/\(.*?\)/g, ""));
  words.lang = "en-IN";
  speechSynthesis.speak(words);
}
