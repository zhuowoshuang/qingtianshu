"use client";

import { useEffect, useRef } from "react";

type Options = { disabled?: boolean; intervalMs?: number };

export function useResourceAutoRefresh(refresh: () => void, options: Options = {}) {
  const callback = useRef(refresh);
  callback.current = refresh;
  const disabled = Boolean(options.disabled);
  const intervalMs = options.intervalMs ?? 60_000;

  useEffect(() => {
    if (disabled) return;
    const run = () => { if (document.visibilityState === "visible") callback.current(); };
    const onVisibility = () => { if (document.visibilityState === "visible") callback.current(); };
    window.addEventListener("focus", run);
    document.addEventListener("visibilitychange", onVisibility);
    const timer = window.setInterval(run, intervalMs);
    const channel = typeof BroadcastChannel !== "undefined" ? new BroadcastChannel("qs-resource-changed") : null;
    if (channel) channel.onmessage = run;
    return () => {
      window.removeEventListener("focus", run);
      document.removeEventListener("visibilitychange", onVisibility);
      window.clearInterval(timer);
      channel?.close();
    };
  }, [disabled, intervalMs]);
}
