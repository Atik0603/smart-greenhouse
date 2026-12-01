// Dashboard live updates over WS /api/ws (Phase 12).
// One socket for the whole page; components subscribe to events and to the connection status.
import { API_BASE } from "./api";

export type RealtimeEvent = { type: string; payload: unknown };
export type ConnectionStatus = "connected" | "connecting" | "down";

/** Payload of a `reading.created` frame. */
export interface LiveReading {
  device_id: string;
  value: number;
  unit: string;
  source: string;
  recorded_at: string;
  location_id: string | null;
  zone_id: string | null;
}

export function isReadingCreated(e: RealtimeEvent): e is { type: "reading.created"; payload: LiveReading } {
  return e.type === "reading.created";
}

const WS_URL = API_BASE.replace(/^http/, "ws") + "/api/ws";
const FIRST_RETRY_MS = 1000;
const MAX_RETRY_MS = 10_000;

const eventListeners = new Set<(e: RealtimeEvent) => void>();
const statusListeners = new Set<(s: ConnectionStatus) => void>();

let socket: WebSocket | null = null;
let status: ConnectionStatus = "down";
let retryMs = FIRST_RETRY_MS;
let retryTimer: number | undefined;

function setStatus(next: ConnectionStatus) {
  status = next;
  statusListeners.forEach((listener) => listener(next));
}

function hasListeners() {
  return eventListeners.size + statusListeners.size > 0;
}

function connect() {
  if (socket || !hasListeners()) return;
  setStatus("connecting");
  const ws = new WebSocket(WS_URL);
  socket = ws;

  ws.onopen = () => {
    if (socket !== ws) return;
    retryMs = FIRST_RETRY_MS;
    setStatus("connected");
  };

  ws.onmessage = (message) => {
    let event: RealtimeEvent;
    try {
      event = JSON.parse(message.data);
    } catch {
      return; // ignore anything that isn't JSON
    }
    eventListeners.forEach((listener) => listener(event));
  };

  ws.onclose = () => {
    if (socket !== ws) return; // an old socket we already replaced or closed on purpose
    socket = null;
    setStatus("down");
    if (hasListeners()) {
      retryTimer = window.setTimeout(connect, retryMs);
      retryMs = Math.min(retryMs * 2, MAX_RETRY_MS); // 1 s, 2 s, 4 s, 8 s, 10 s, 10 s, ...
    }
  };
  // onerror needs no handler: the browser always follows an error with onclose.
}

function disconnectIfUnused() {
  if (hasListeners()) return;
  window.clearTimeout(retryTimer);
  const ws = socket;
  socket = null;
  ws?.close();
  setStatus("down");
}

export function subscribeRealtime(onEvent: (event: RealtimeEvent) => void): () => void {
  eventListeners.add(onEvent);
  connect();
  return () => {
    eventListeners.delete(onEvent);
    disconnectIfUnused();
  };
}

export function subscribeConnection(onStatus: (status: ConnectionStatus) => void): () => void {
  statusListeners.add(onStatus);
  onStatus(status); // tell the new listener the current status straight away
  connect();
  return () => {
    statusListeners.delete(onStatus);
    disconnectIfUnused();
  };
}