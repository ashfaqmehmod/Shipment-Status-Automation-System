import { useCallback, useEffect, useRef } from "react";

export function usePolling(callback: () => Promise<void> | void, intervalMs = 30_000): () => void {
  const savedCallback = useRef(callback);
  const inFlight = useRef(false);

  useEffect(() => {
    savedCallback.current = callback;
  }, [callback]);

  const execute = useCallback(async () => {
    if (inFlight.current) return;
    inFlight.current = true;
    try {
      await savedCallback.current();
    } finally {
      inFlight.current = false;
    }
  }, []);

  useEffect(() => {
    // WHY: Guard unmount cleanup so stale intervals never leak after route changes or logout.
    const id = window.setInterval(() => {
      void execute();
    }, intervalMs);
    return () => window.clearInterval(id);
  }, [execute, intervalMs]);

  return () => {
    void execute();
  };
}
