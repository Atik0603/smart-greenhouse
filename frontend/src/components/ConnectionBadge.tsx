import { useConnectionStatus } from "../services/useConnectionStatus";

const STYLES = {
  connected: { dot: "bg-emerald-500", text: "text-emerald-700", label: "Live" },
  connecting: { dot: "bg-amber-400 animate-pulse", text: "text-amber-700", label: "Connecting…" },
  down: { dot: "bg-red-500", text: "text-red-700", label: "Offline · polling" },
} as const;

export function ConnectionBadge() {
  const style = STYLES[useConnectionStatus()];
  return (
    <span
      className={`flex items-center gap-1.5 text-xs font-medium ${style.text}`}
      title="Live updates over WebSocket /api/ws; panels poll the API while it is down"
    >
      <span className={`h-2 w-2 rounded-full ${style.dot}`} />
      {style.label}
    </span>
  );
}