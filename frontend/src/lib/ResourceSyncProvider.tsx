"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";

import { fetchAPI } from "@/lib/api";
import { DataRuntimeStatus, diffResourceVersions, RESOURCE_CHANNEL_NAME, RESOURCE_EVENT_NAME, ResourceChangeDetail } from "@/lib/resourceSync";

type ResourceSyncContextValue = { status: DataRuntimeStatus | null; transport: "connecting" | "stream" | "polling"; refreshStatus: () => Promise<void> };
const ResourceSyncContext = createContext<ResourceSyncContextValue>({ status: null, transport: "connecting", refreshStatus: async () => undefined });

function dispatchResourceChange(detail: ResourceChangeDetail) {
  window.dispatchEvent(new CustomEvent<ResourceChangeDetail>(RESOURCE_EVENT_NAME, { detail }));
}

export function ResourceSyncProvider({ children }: { children: React.ReactNode }) {
  const [status, setStatus] = useState<DataRuntimeStatus | null>(null);
  const [transport, setTransport] = useState<ResourceSyncContextValue["transport"]>("connecting");
  const versionsRef = useRef<DataRuntimeStatus["resource_versions"]>({});
  const initializedRef = useRef(false);

  const refreshStatus = useCallback(async () => {
    try {
      const next = await fetchAPI<DataRuntimeStatus>("/data/status", { timeoutMs: 10_000 });
      if (initializedRef.current) {
        for (const resource of diffResourceVersions(versionsRef.current, next.resource_versions || {})) {
          dispatchResourceChange({ resource, version: next.resource_versions[resource]?.version });
        }
      }
      versionsRef.current = next.resource_versions || {};
      initializedRef.current = true;
      setStatus(next);
    } catch {
      setTransport("polling");
    }
  }, []);

  useEffect(() => {
    void refreshStatus();
    const poller = window.setInterval(() => void refreshStatus(), 15_000);
    return () => window.clearInterval(poller);
  }, [refreshStatus]);

  useEffect(() => {
    const channel = typeof BroadcastChannel !== "undefined" ? new BroadcastChannel(RESOURCE_CHANNEL_NAME) : null;
    if (channel) channel.onmessage = (event: MessageEvent<ResourceChangeDetail>) => dispatchResourceChange(event.data || {});
    if (typeof EventSource === "undefined") {
      setTransport("polling");
      return () => channel?.close();
    }
    const source = new EventSource("/api/data/events");
    source.onopen = () => setTransport("stream");
    source.addEventListener("resource_changed", (event) => {
      try {
        const detail = JSON.parse((event as MessageEvent).data) as ResourceChangeDetail;
        dispatchResourceChange(detail);
        channel?.postMessage(detail);
        void refreshStatus();
      } catch {
        // Keep the last verified status if an event is malformed.
      }
    });
    source.onerror = () => setTransport("polling");
    return () => { source.close(); channel?.close(); };
  }, [refreshStatus]);

  return <ResourceSyncContext.Provider value={{ status, transport, refreshStatus }}>{children}</ResourceSyncContext.Provider>;
}

export function useDataFreshness() {
  return useContext(ResourceSyncContext);
}
