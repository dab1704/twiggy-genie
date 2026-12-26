// Every call to our server goes through this file.
// The token is the user's key card. It is kept in this browser only.

const KEY = "twiggy-token";

function read() {
  try { return localStorage.getItem(KEY); } catch { return null; }
}
let token = read();

export const hasToken = () => Boolean(token);

export function setToken(value) {
  token = value;
  try {
    if (value) localStorage.setItem(KEY, value);
    else localStorage.removeItem(KEY);
  } catch { /* private browsing: the token lives until the tab closes */ }
}

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

const OFFLINE = "I can't reach the kitchen. The free server may be waking up, so try again in a minute.";

async function request(method, path, body) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (token) headers.Authorization = `Bearer ${token}`;
  let response;
  try {
    response = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new ApiError(0, "OFFLINE", OFFLINE);
  }
  return response;
}

async function fail(response) {
  const data = await response.json().catch(() => null);
  if (response.status === 401 && token) {
    setToken(null);
    window.dispatchEvent(new Event("signed-out"));
  }
  throw new ApiError(response.status, data?.error?.code || "ERROR", data?.error?.message || OFFLINE);
}

export async function api(method, path, body) {
  const response = await request(method, path, body);
  if (!response.ok) await fail(response);
  return response.json();
}

// Sends one chat message and calls onEvent(name, data) for each thing Genie does.
// The server streams events that look like:   event: text \n data: {...} \n\n
export async function sendChat(message, onEvent) {
  const response = await request("POST", "/api/chat", { message });
  if (!response.ok) await fail(response);
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let waiting = "";
  for (;;) {
    let part;
    try { part = await reader.read(); } catch { throw new ApiError(0, "OFFLINE", OFFLINE); }
    if (part.done) return;
    waiting += part.value;
    const blocks = waiting.split("\n\n");
    waiting = blocks.pop(); // the last piece may be cut in half
    for (const block of blocks) {
      const name = block.match(/^event: (.*)$/m)?.[1];
      const data = block.match(/^data: (.*)$/m)?.[1];
      if (name && data) onEvent(name, JSON.parse(data));
    }
  }
}
