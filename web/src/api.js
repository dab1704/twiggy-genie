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

async function request(method, path, body, { as = token, signal } = {}) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (as) headers.Authorization = `Bearer ${as}`;
  let response;
  try {
    response = await fetch(path, { method, headers, signal, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch {
    throw new ApiError(0, "OFFLINE", OFFLINE);
  }
  return response;
}

async function fail(response, mine = true) {
  const data = await response.json().catch(() => null);
  if (mine && response.status === 401 && token) {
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

// The same, but as a test person from the Safety Lab. Your own login is not used.
export async function apiAs(as, method, path, body) {
  const response = await request(method, path, body, { as });
  if (!response.ok) await fail(response, false);
  return response.json();
}

// Sends one chat message and calls onEvent(name, data) for each thing Genie does.
// The server streams events that look like:   event: text \n data: {...} \n\n
export async function sendChat(message, onEvent) {
  const response = await request("POST", "/api/chat", { message });
  if (!response.ok) await fail(response);
  await readEvents(response, onEvent);
}

// Opens the live line for orders. It stays open until every order is delivered or cancelled.
export async function watchOrders(onEvent, signal) {
  const response = await request("GET", "/api/orders/live", undefined, { signal });
  if (!response.ok) await fail(response);
  await readEvents(response, onEvent);
}

async function readEvents(response, onEvent) {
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

// One real MCP tool call, the same way an outside AI app would make it, with any token.
// Returns {ok: true, data} or {ok: false, code}. A code is the server's own reason for refusing.
export async function callTool(userToken, tool, args) {
  const response = await fetch("/mcp", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json, text/event-stream", Authorization: `Bearer ${userToken}` },
    body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name: tool, arguments: args } }),
  });
  if (!response.ok) throw new ApiError(response.status, "ERROR", OFFLINE);
  const { result } = await response.json();
  if (!result) throw new ApiError(500, "ERROR", OFFLINE);
  if (!result.isError) return { ok: true, data: result.structuredContent };
  const text = result.content?.[0]?.text || "";
  const code = text.match(/\b([A-Z]+(?:_[A-Z]+)+)\b/)?.[1] || (/validation error/i.test(text) ? "INVALID_INPUT" : null);
  if (!code) throw new ApiError(500, "ERROR", text || OFFLINE); // no clear reason: do not count it as a refusal
  return { ok: false, code, message: text.replace(/^Error executing tool \w+: /, "").replace(`${code}: `, "") };
}
