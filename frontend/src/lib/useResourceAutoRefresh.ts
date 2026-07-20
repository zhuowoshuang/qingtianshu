"use client";

import { useEffect, useRef } from "react";
import { matchesResourceEvent, RESOURCE_EVENT_NAME, ResourceChangeDetail, ResourceName } from "@/lib/resourceSync";

type Options = { disabled?: boolean; intervalMs?: number; resources?: ResourceName[] };

export function useResourceAutoRefresh(refresh: () => void, options: Options = {}) {
  const callback = useRef(refresh);
  callback.current = refresh;
  const disabled = Boolean(options.disabled);
  const intervalMs = options.intervalMs ?? 15_000;
  const resourcesKey = (options.resources || []).slice().sort().join(",");

  useEffect(() => {
    if (disabled) return;
    let debounceTimer: number | undefined;
    const run = () => {
      if (document.visibilityState !== "visible") return;
      window.clearTimeout(debounceTimer);
      debounceTimer = window.setTimeout(() => callback.current(), 80);
    };
    const onResourceChange = (event: Event) => {
      const resources = resourcesKey ? (resourcesKey.split(",") as ResourceName[]) : [];
      if (!resources.length || matchesResourceEvent((event as CustomEvent<ResourceChangeDetail>).detail || {}, resources)) run();
    };
    const onVisibility = () => { if (document.visibilityState === "visible") callback.current(); };
    window.addEventListener("focus", run);
    window.addEventListener(RESOURCE_EVENT_NAME, onResourceChange);
    document.addEventListener("visibilitychange", onVisibility);
    const timer = window.setInterval(run, intervalMs);
    return () => {
      window.removeEventListener("focus", run);
      window.removeEventListener(RESOURCE_EVENT_NAME, onResourceChange);
      document.removeEventListener("visibilitychange", onVisibility);
      window.clearInterval(timer);
      window.clearTimeout(debounceTimer);
    };
  }, [disabled, intervalMs, resourcesKey]);
}
