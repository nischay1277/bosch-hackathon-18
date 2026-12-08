import { useEffect, useState } from "react";

/** Call the LogPulse API (logpulse/api/web.py). GET without a body, POST with one. */
export async function api(path, body) {
  const r = await fetch(`/api${path}`, body === undefined ? {} : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `${r.status} ${r.statusText}`);
  return data;
}

export function useApi(path) {
  const [state, setState] = useState({ data: null, err: null });
  useEffect(() => {
    if (!path) return;
    let alive = true, timer;
    setState({ data: null, err: null });
    const load = (tries) => api(path).then((d) => alive && setState({ data: d, err: null })).catch((e) => {
      if (alive && tries > 0) timer = setTimeout(() => load(tries - 1), 1500);   // the backend may still be starting
      else if (alive) setState({ data: null, err: e.message });
    });
    load(8);
    return () => { alive = false; clearTimeout(timer); };
  }, [path]);
  return [state.data, state.err];
}

/* Routes live in the hash: #/chat/<id>, #/m3/<section>, #/systems, #/alerts/<system>, #/how */
export function readRoute() {
  const [page, arg, ...rest] = window.location.hash.replace(/^#\/?/, "").split("/");
  return { page: ["overview", "live", "m1", "try", "chat", "systems", "trends", "alerts", "how", "parser", "team", "graph", "m3"].includes(page) ? page : "overview", arg: arg || "", rest };
}
export const navigate = (path) => { window.location.hash = path; };

/** Read a server-sent-events reply from a POST and call onEvent({type, data}) for each event as it arrives. */
export const streamAsk = (chatId, body, onEvent) => streamPost(`/chats/${chatId}/stream`, body, onEvent);

export async function streamPost(path, body, onEvent) {
  const r = await fetch(`/api${path}`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (!r.ok) {
    const d = await r.json().catch(() => ({}));
    throw new Error(typeof d.detail === "string" ? d.detail : `${r.status} ${r.statusText}`);
  }
  const reader = r.body.getReader(), dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, i);
      buf = buf.slice(i + 2);
      if (chunk.startsWith("data: ")) onEvent(JSON.parse(chunk.slice(6)));
    }
  }
}

/** Open a new chat and hand it a first question; the chat page streams the answer. */
export async function askInNewChat(title, question, by = "you") {
  const c = await api("/chats", { title, by });
  sessionStorage.setItem(`pending-${c.id}`, JSON.stringify(question));
  navigate(`/chat/${c.id}`);
}

/** "Ask about this alert": a new chat where all four specialists investigate the alert. */
export const askAlert = (system, name, alert) => askInNewChat(`${name}: ${alert.plain}`, {
  text: `Investigate the alert ${alert.anomaly_id} on the ${name} (${alert.plain})`,
  trigger: "alert", dataset: system, anomaly_id: alert.anomaly_id,
}, "alert");
