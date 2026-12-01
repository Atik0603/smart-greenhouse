import { useEffect, useState } from "react";
import { subscribeConnection, type ConnectionStatus } from "./realtime";

/** The live socket status, re-rendering the component whenever it changes. */
export function useConnectionStatus(): ConnectionStatus {
  const [status, setStatus] = useState<ConnectionStatus>("connecting");
  useEffect(() => subscribeConnection(setStatus), []);
  return status;
}