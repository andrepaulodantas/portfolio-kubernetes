"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  drainNode,
  fetchAudit,
  fetchCluster,
  promoteCanary,
  resetCluster,
  rollbackRollout,
  startRollout,
  triggerTrafficSpike,
  uncordonNode,
} from "@/lib/api";
import type { ClusterSnapshot, ManifestAudit, PodInfo } from "@/lib/types";
import { Sparkline } from "./Sparkline";
import { UtilizationBar } from "./UtilizationBar";

type Tab = "overview" | "manifests";

function statusTone(status: string): string {
  if (status === "Ready" || status === "Running" || status === "pass" || status === "completed") {
    return "bg-emerald-400";
  }
  if (status === "SchedulingDisabled" || status === "progressing" || status === "draining") {
    return "bg-amber-400";
  }
  return "bg-rose-400";
}

function podTone(pod: PodInfo): string {
  if (pod.role === "canary") return "border-violet-400/40 bg-violet-400/10 text-violet-100";
  if (!pod.ready || pod.phase !== "Running") return "border-rose-400/40 bg-rose-400/10 text-rose-100";
  if (pod.cpuUtilization > 80) return "border-amber-400/40 bg-amber-400/10 text-amber-100";
  return "border-pulse-400/30 bg-pulse-400/10 text-pulse-300";
}

export function Console() {
  const [tab, setTab] = useState<Tab>("overview");
  const [cluster, setCluster] = useState<ClusterSnapshot | null>(null);
  const [audit, setAudit] = useState<ManifestAudit | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [selectedFile, setSelectedFile] = useState<string>("deployment.yaml");

  const refresh = useCallback(async () => {
    try {
      const snapshot = await fetchCluster();
      setCluster(snapshot);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to reach the control plane");
    }
  }, []);

  useEffect(() => {
    void refresh();
    const timer = window.setInterval(() => {
      void refresh();
    }, 1000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  useEffect(() => {
    if (tab !== "manifests") return;
    void fetchAudit()
      .then((report) => {
        setAudit(report);
        if (report.files[0] && !report.files.some((file) => file.name === selectedFile)) {
          setSelectedFile(report.files[0].name);
        }
      })
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : "Manifest audit failed");
      });
  }, [tab, selectedFile]);

  const run = async (label: string, action: () => Promise<unknown>) => {
    setBusy(label);
    try {
      await action();
      await refresh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Operation failed");
    } finally {
      setBusy(null);
    }
  };

  const checkoutHpa = cluster?.hpas.find((hpa) => hpa.name === "checkout-api");
  const selectedYaml = audit?.files.find((file) => file.name === selectedFile)?.content ?? "";
  const failedFindings = useMemo(
    () => audit?.findings.filter((finding) => !finding.passed) ?? [],
    [audit],
  );

  return (
    <div className="mx-auto min-h-screen max-w-[1440px] px-5 py-3">
      <header className="mb-3 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-pulse-400/15 ring-1 ring-pulse-400/40">
            <svg viewBox="0 0 32 32" className="h-7 w-7 text-pulse-400" fill="none">
              <path d="M16 3.5 27 9.5v13L16 28.5 5 22.5v-13L16 3.5Z" stroke="currentColor" strokeWidth="1.8" />
              <path d="M16 10v12M10.5 13.2 16 16l5.5-2.8" stroke="currentColor" strokeWidth="1.8" />
            </svg>
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-xl font-semibold tracking-tight">KubePulse</h1>
              <span className="rounded-full bg-white/5 px-2 py-0.5 font-mono text-[11px] text-slate-300">
                {cluster?.cluster.name ?? "prod-east-1"}
              </span>
            </div>
            <p className="text-sm text-slate-400">
              Cluster topology, HPA autoscaling, and progressive rollout control plane
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <nav className="mr-2 flex rounded-lg border border-white/10 bg-white/5 p-1">
            {(["overview", "manifests"] as Tab[]).map((item) => (
              <button
                key={item}
                className={`rounded-md px-3 py-1.5 text-sm capitalize ${
                  tab === item ? "bg-pulse-400 text-ink-950" : "text-slate-300 hover:text-white"
                }`}
                onClick={() => setTab(item)}
              >
                {item}
              </button>
            ))}
          </nav>
          <span className="hidden items-center gap-2 rounded-full border border-white/10 px-3 py-1.5 text-xs text-slate-300 md:flex">
            <span className={`h-2 w-2 rounded-full ${error ? "bg-rose-400" : "bg-emerald-400"}`} />
            {error ? "API unreachable" : "Live"}
          </span>
          <button className="btn-ghost" onClick={() => void run("reset", resetCluster)} disabled={busy !== null}>
            Reset cluster
          </button>
        </div>
      </header>

      {error ? (
        <div className="mb-4 rounded-xl border border-rose-400/30 bg-rose-400/10 px-4 py-2 text-sm text-rose-100">
          {error}
        </div>
      ) : null}

      {tab === "overview" && cluster ? (
        <>
          <section className="mb-3 grid grid-cols-2 gap-3 md:grid-cols-6">
            <Kpi label="Nodes ready" value={`${cluster.summary.nodesReady}/${cluster.summary.nodesTotal}`} hint={cluster.cluster.version} />
            <Kpi label="Pods running" value={`${cluster.summary.podsRunning}/${cluster.summary.podsTotal}`} hint={`${cluster.summary.deployments} deployments`} />
            <Kpi label="CPU utilization" value={`${cluster.summary.cpuUtilization}%`} hint="Worker average" />
            <Kpi label="Memory utilization" value={`${cluster.summary.memoryUtilization}%`} hint="Worker average" />
            <Kpi label="Request rate" value={`${Math.round(cluster.summary.requestsPerSecond)} rps`} hint={cluster.traffic.spike_active ? "Spike active" : "Baseline"} />
            <Kpi label="HPA targets" value={String(cluster.summary.hpaCount)} hint={checkoutHpa ? `checkout ${checkoutHpa.current_replicas} replicas` : "autoscaling"} />
          </section>

          <section className="mb-3 grid grid-cols-12 gap-3">
              <div className="panel col-span-12 p-3 xl:col-span-7">
              <div className="mb-3 flex items-center justify-between">
                <div>
                  <h2 className="text-sm font-semibold uppercase tracking-[0.16em] text-slate-400">Cluster topology</h2>
                  <p className="text-sm text-slate-300">Nodes, scheduled pods, and live utilization</p>
                </div>
                <span className="font-mono text-xs text-slate-400">{cluster.cluster.region}</span>
              </div>
              <div className="grid gap-3 md:grid-cols-2">
                {cluster.nodes.map((node) => {
                  const pods = cluster.pods.filter((pod) => pod.node === node.name);
                  return (
                    <article key={node.name} className="rounded-xl border border-white/10 bg-ink-800/80 p-2.5">
                      <div className="mb-2 flex items-start justify-between gap-2">
                        <div>
                          <div className="flex items-center gap-2">
                            <span className={`h-2 w-2 rounded-full ${statusTone(node.status)}`} />
                            <h3 className="font-mono text-sm">{node.name}</h3>
                          </div>
                          <p className="mt-1 text-xs text-slate-400">
                            {node.role} · {node.zone} · {node.instance_type}
                          </p>
                        </div>
                        <span className="rounded-md bg-white/5 px-2 py-1 text-[11px] text-slate-300">{node.status}</span>
                      </div>
                      <div className="mb-3 grid grid-cols-2 gap-3">
                        <UtilizationBar label="CPU" value={node.cpuUtilization} />
                        <UtilizationBar label="Memory" value={node.memoryUtilization} tone="blue" />
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {pods.length === 0 ? (
                          <span className="text-xs text-slate-500">No pods scheduled</span>
                        ) : (
                          pods.map((pod) => (
                            <span
                              key={pod.name}
                              title={`${pod.deployment} · CPU ${pod.cpuUtilization}% · ${pod.phase}`}
                              className={`rounded-md border px-1.5 py-0.5 font-mono text-[10px] ${podTone(pod)}`}
                            >
                              {pod.deployment}
                            </span>
                          ))
                        )}
                      </div>
                    </article>
                  );
                })}
              </div>
            </div>

            <div className="col-span-12 flex flex-col gap-4 xl:col-span-5">
              <div className="panel p-3">
                <div className="mb-2 flex items-center justify-between">
                  <div>
                    <h2 className="text-sm font-semibold uppercase tracking-[0.16em] text-slate-400">HPA metrics</h2>
                    <p className="text-sm text-slate-300">checkout-api CPU vs replica count</p>
                  </div>
                  {checkoutHpa ? (
                    <div className="text-right font-mono text-xs text-slate-300">
                      <div>{checkoutHpa.current_cpu_utilization}% CPU</div>
                      <div>
                        {checkoutHpa.current_replicas}/{checkoutHpa.max_replicas} replicas
                      </div>
                    </div>
                  ) : null}
                </div>
                <Sparkline points={cluster.history.cpu.map((point) => ({ value: point.cpu }))} max={100} />
                <Sparkline
                  points={cluster.history.replicas.map((point) => ({ value: point.replicas }))}
                  color="#7aa2ff"
                  fill="rgba(122, 162, 255, 0.16)"
                  max={12}
                />
                <div className="mt-2 grid grid-cols-3 gap-2 text-xs text-slate-400">
                  <div>Target {checkoutHpa?.target_cpu_utilization ?? 65}%</div>
                  <div>Min {checkoutHpa?.min_replicas ?? 3}</div>
                  <div>Desired {checkoutHpa?.desired_replicas ?? "-"}</div>
                </div>
              </div>

              <div className="panel p-3">
                <h2 className="mb-1 text-sm font-semibold uppercase tracking-[0.16em] text-slate-400">Operations</h2>
                <p className="mb-2 text-sm text-slate-300">Drive load, rollouts, and node maintenance against the live control loop.</p>
                <div className="grid grid-cols-2 gap-2">
                  <button className="btn-warn" disabled={busy !== null} onClick={() => void run("spike", triggerTrafficSpike)}>
                    Trigger traffic spike
                  </button>
                  <button
                    className="btn-primary"
                    disabled={busy !== null || cluster.rollout.status === "progressing"}
                    onClick={() => void run("rolling", () => startRollout("RollingUpdate"))}
                  >
                    Start rolling update
                  </button>
                  <button
                    className="btn-ghost"
                    disabled={busy !== null || cluster.rollout.status === "progressing"}
                    onClick={() => void run("canary", () => startRollout("Canary"))}
                  >
                    Start canary rollout
                  </button>
                  <button
                    className="btn-ghost"
                    disabled={busy !== null || cluster.rollout.strategy !== "Canary" || cluster.rollout.status !== "progressing"}
                    onClick={() => void run("promote", promoteCanary)}
                  >
                    Promote canary
                  </button>
                  <button className="btn-danger" disabled={busy !== null} onClick={() => void run("rollback", rollbackRollout)}>
                    Rollback
                  </button>
                  <button className="btn-ghost" disabled={busy !== null} onClick={() => void run("drain", () => drainNode())}>
                    Drain worker node
                  </button>
                </div>
                {cluster.nodes.some((node) => node.unschedulable) ? (
                  <button
                    className="btn-ghost mt-2 w-full"
                    disabled={busy !== null}
                    onClick={() => {
                      const cordoned = cluster.nodes.find((node) => node.unschedulable);
                      if (cordoned) void run("uncordon", () => uncordonNode(cordoned.name));
                    }}
                  >
                    Uncordon drained node
                  </button>
                ) : null}
                <div className="mt-3 space-y-2 rounded-xl bg-white/5 p-3 text-sm">
                  <div className="flex items-center justify-between">
                    <span className="text-slate-400">Rollout</span>
                    <span className="font-mono text-xs uppercase text-slate-200">{cluster.rollout.status}</span>
                  </div>
                  <div className="h-1.5 overflow-hidden rounded-full bg-white/10">
                    <div className="h-full bg-pulse-400" style={{ width: `${cluster.rollout.progress_percent}%` }} />
                  </div>
                  <p className="text-slate-300">{cluster.rollout.message}</p>
                  <p className="text-slate-400">{cluster.traffic.message}</p>
                  <p className="text-slate-400">{cluster.drain.message}</p>
                </div>
              </div>
            </div>
          </section>

          <section className="grid grid-cols-12 gap-4">
            <div className="panel col-span-12 p-3 lg:col-span-5">
              <h2 className="mb-3 text-sm font-semibold uppercase tracking-[0.16em] text-slate-400">Deployments</h2>
              <div className="overflow-hidden rounded-xl border border-white/10">
                <table className="w-full text-left text-sm">
                  <thead className="bg-white/5 text-xs uppercase tracking-wide text-slate-400">
                    <tr>
                      <th className="px-3 py-2 font-medium">Name</th>
                      <th className="px-3 py-2 font-medium">Ready</th>
                      <th className="px-3 py-2 font-medium">Image</th>
                    </tr>
                  </thead>
                  <tbody>
                    {cluster.deployments.map((deployment) => (
                      <tr key={`${deployment.namespace}/${deployment.name}`} className="border-t border-white/5">
                        <td className="px-3 py-2">
                          <div className="font-medium">{deployment.name}</div>
                          <div className="font-mono text-[11px] text-slate-500">{deployment.namespace}</div>
                        </td>
                        <td className="px-3 py-2 font-mono text-xs">
                          {deployment.ready_replicas}/{deployment.replicas}
                        </td>
                        <td className="px-3 py-2 font-mono text-[11px] text-slate-300">{deployment.image.split("/").pop()}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
            <div className="panel col-span-12 p-3 lg:col-span-7">
              <h2 className="mb-3 text-sm font-semibold uppercase tracking-[0.16em] text-slate-400">Live event stream</h2>
              <div className="max-h-[132px] space-y-1.5 overflow-auto pr-1">
                {cluster.events.map((event) => (
                  <div key={event.id} className="rounded-lg border border-white/5 bg-white/[0.03] px-3 py-2">
                    <div className="flex items-center justify-between gap-3 text-xs">
                      <span className={event.type === "Warning" ? "text-amber-300" : "text-pulse-300"}>{event.reason}</span>
                      <span className="font-mono text-slate-500">{event.timestamp.slice(11, 19)}</span>
                    </div>
                    <p className="mt-1 text-sm text-slate-200">{event.message}</p>
                    <p className="font-mono text-[11px] text-slate-500">{event.involved_object}</p>
                  </div>
                ))}
              </div>
            </div>
          </section>
        </>
      ) : null}

      {tab === "manifests" ? (
        <section className="grid grid-cols-12 gap-4">
          <div className="panel col-span-12 p-4 lg:col-span-4">
            <h2 className="text-sm font-semibold uppercase tracking-[0.16em] text-slate-400">Manifest audit</h2>
            {audit ? (
              <>
                <div className="mt-3 flex items-end justify-between">
                  <div>
                    <div className="text-4xl font-semibold text-pulse-300">{audit.score}</div>
                    <div className="text-sm text-slate-400">Best-practice score</div>
                  </div>
                  <span className={`rounded-full px-3 py-1 text-xs uppercase ${audit.status === "pass" ? "bg-emerald-400/15 text-emerald-300" : "bg-rose-400/15 text-rose-300"}`}>
                    {audit.status}
                  </span>
                </div>
                <div className="mt-4 grid grid-cols-3 gap-2 text-center text-sm">
                  <div className="rounded-lg bg-white/5 p-2">
                    <div className="font-mono">{audit.passed}</div>
                    <div className="text-xs text-slate-400">Passed</div>
                  </div>
                  <div className="rounded-lg bg-white/5 p-2">
                    <div className="font-mono">{audit.warnings}</div>
                    <div className="text-xs text-slate-400">Warnings</div>
                  </div>
                  <div className="rounded-lg bg-white/5 p-2">
                    <div className="font-mono">{audit.errors}</div>
                    <div className="text-xs text-slate-400">Errors</div>
                  </div>
                </div>
                <div className="mt-4 space-y-2">
                  {audit.files.map((file) => (
                    <button
                      key={file.name}
                      onClick={() => setSelectedFile(file.name)}
                      className={`flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-sm ${
                        selectedFile === file.name ? "bg-pulse-400/15 text-pulse-300" : "bg-white/5 text-slate-300"
                      }`}
                    >
                      <span className="font-mono">{file.name}</span>
                    </button>
                  ))}
                </div>
              </>
            ) : (
              <p className="mt-3 text-sm text-slate-400">Loading audit report…</p>
            )}
          </div>
          <div className="panel col-span-12 p-4 lg:col-span-8">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold uppercase tracking-[0.16em] text-slate-400">Live YAML inspector</h2>
              <span className="font-mono text-xs text-slate-400">{selectedFile}</span>
            </div>
            <pre className="max-h-[360px] overflow-auto rounded-xl bg-ink-950 p-4 font-mono text-[12px] leading-5 text-slate-200">
              {selectedYaml || "Select a manifest to inspect."}
            </pre>
            <h3 className="mb-2 mt-4 text-sm font-semibold text-slate-300">Findings</h3>
            <div className="max-h-[220px] space-y-2 overflow-auto">
              {(failedFindings.length ? failedFindings : audit?.findings.slice(0, 8) ?? []).map((finding, index) => (
                <div key={`${finding.id}-${finding.resource}-${index}`} className="rounded-lg border border-white/5 px-3 py-2 text-sm">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs text-slate-400">{finding.resource}</span>
                    <span className={finding.passed ? "text-emerald-300" : "text-amber-300"}>
                      {finding.passed ? "pass" : finding.severity}
                    </span>
                  </div>
                  <p className="text-slate-200">{finding.message}</p>
                </div>
              ))}
            </div>
          </div>
        </section>
      ) : null}

      {!cluster && tab === "overview" ? (
        <div className="panel p-8 text-center text-slate-400">Connecting to the KubePulse control plane…</div>
      ) : null}
    </div>
  );
}

function Kpi({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <div className="kpi">
      <div className="text-[11px] uppercase tracking-[0.16em] text-slate-400">{label}</div>
      <div className="mt-1 text-2xl font-semibold tracking-tight">{value}</div>
      <div className="text-xs text-slate-500">{hint}</div>
    </div>
  );
}
