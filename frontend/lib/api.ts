import type { ClusterSnapshot, ManifestAudit } from "./types";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://localhost:8000";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
    cache: "no-store",
  });
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(detail || `Request failed: ${response.status}`);
  }
  return response.json() as Promise<T>;
}

export function fetchCluster(): Promise<ClusterSnapshot> {
  return request<ClusterSnapshot>("/api/cluster");
}

export function fetchAudit(): Promise<ManifestAudit> {
  return request<ManifestAudit>("/api/manifests/audit");
}

export function triggerTrafficSpike(): Promise<unknown> {
  return request("/api/actions/traffic-spike", {
    method: "POST",
    body: JSON.stringify({ deployment: "checkout-api", duration_seconds: 24 }),
  });
}

export function startRollout(strategy: "RollingUpdate" | "Canary"): Promise<unknown> {
  return request("/api/actions/rollout", {
    method: "POST",
    body: JSON.stringify({
      strategy,
      deployment: "checkout-api",
      namespace: "payments",
    }),
  });
}

export function promoteCanary(): Promise<unknown> {
  return request("/api/actions/rollout/promote", { method: "POST" });
}

export function rollbackRollout(): Promise<unknown> {
  return request("/api/actions/rollback", { method: "POST" });
}

export function drainNode(node = "ip-10-0-2-21"): Promise<unknown> {
  return request("/api/actions/drain", {
    method: "POST",
    body: JSON.stringify({ node }),
  });
}

export function uncordonNode(node: string): Promise<unknown> {
  return request("/api/actions/uncordon", {
    method: "POST",
    body: JSON.stringify({ node }),
  });
}

export function resetCluster(): Promise<unknown> {
  return request("/api/actions/reset", { method: "POST" });
}
