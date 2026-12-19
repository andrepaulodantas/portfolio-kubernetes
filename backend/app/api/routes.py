"""REST endpoints for cluster topology, operations, and manifest audits."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.cluster.engine import get_engine
from app.manifests.validator import audit_manifests

from .schemas import DrainRequest, RolloutRequest, TrafficSpikeRequest, UncordonRequest

router = APIRouter(prefix="/api")


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "kubepulse-api"}


@router.get("/cluster")
def cluster_snapshot() -> dict:
    return get_engine().snapshot()


@router.get("/cluster/topology")
def cluster_topology() -> dict:
    snapshot = get_engine().snapshot()
    nodes = []
    for node in snapshot["nodes"]:
        node_pods = [pod for pod in snapshot["pods"] if pod["node"] == node["name"]]
        deployments = sorted({pod["deployment"] for pod in node_pods})
        nodes.append({**node, "pods": node_pods, "deployments": deployments})
    return {
        "cluster": snapshot["cluster"],
        "summary": snapshot["summary"],
        "nodes": nodes,
        "deployments": snapshot["deployments"],
    }


@router.get("/events")
def list_events() -> dict:
    snapshot = get_engine().snapshot()
    return {"events": snapshot["events"]}


@router.get("/hpa")
def list_hpas() -> dict:
    snapshot = get_engine().snapshot()
    return {"hpas": snapshot["hpas"], "history": snapshot["history"], "traffic": snapshot["traffic"]}


@router.post("/actions/traffic-spike")
def traffic_spike(payload: TrafficSpikeRequest) -> dict:
    engine = get_engine()
    traffic = engine.start_traffic_spike(payload.deployment, payload.duration_seconds)
    return {"traffic": traffic, "cluster": engine.snapshot()}


@router.post("/actions/rollout")
def start_rollout(payload: RolloutRequest) -> dict:
    if payload.strategy not in {"RollingUpdate", "Canary"}:
        raise HTTPException(status_code=400, detail="strategy must be RollingUpdate or Canary")
    engine = get_engine()
    try:
        rollout = engine.start_rollout(payload.strategy, payload.deployment, payload.namespace)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"rollout": rollout, "cluster": engine.snapshot()}


@router.post("/actions/rollout/promote")
def promote_canary() -> dict:
    engine = get_engine()
    try:
        rollout = engine.promote_canary()
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"rollout": rollout, "cluster": engine.snapshot()}


@router.post("/actions/rollback")
def rollback() -> dict:
    engine = get_engine()
    try:
        rollout = engine.rollback_rollout()
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"rollout": rollout, "cluster": engine.snapshot()}


@router.post("/actions/drain")
def drain_node(payload: DrainRequest) -> dict:
    engine = get_engine()
    try:
        drain = engine.start_drain(payload.node)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"drain": drain, "cluster": engine.snapshot()}


@router.post("/actions/uncordon")
def uncordon_node(payload: UncordonRequest) -> dict:
    engine = get_engine()
    try:
        node = engine.uncordon(payload.node)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"node": node, "cluster": engine.snapshot()}


@router.post("/actions/reset")
def reset_cluster() -> dict:
    return get_engine().reset()


@router.get("/manifests/audit")
def manifest_audit() -> dict:
    return audit_manifests()
