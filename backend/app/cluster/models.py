"""Domain models for the simulated Kubernetes cluster."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def isoformat(value: datetime | None = None) -> str:
    return (value or utc_now()).isoformat().replace("+00:00", "Z")


PodPhase = Literal["Pending", "Running", "Succeeded", "Failed", "Unknown", "Terminating"]
NodeStatus = Literal["Ready", "NotReady", "SchedulingDisabled"]
RolloutStrategy = Literal["RollingUpdate", "Canary"]
RolloutStatus = Literal["idle", "progressing", "paused", "completed", "rolled_back"]


@dataclass
class ClusterEvent:
    id: str
    timestamp: str
    type: Literal["Normal", "Warning"]
    reason: str
    message: str
    involved_object: str
    namespace: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Node:
    name: str
    role: Literal["control-plane", "worker"]
    status: NodeStatus
    zone: str
    instance_type: str
    cpu_capacity_millicores: int
    memory_capacity_mib: int
    cpu_usage_millicores: int = 0
    memory_usage_mib: int = 0
    unschedulable: bool = False
    kubelet_version: str = "v1.31.2"
    pod_names: list[str] = field(default_factory=list)

    @property
    def cpu_utilization(self) -> float:
        if self.cpu_capacity_millicores == 0:
            return 0.0
        return round(100.0 * self.cpu_usage_millicores / self.cpu_capacity_millicores, 1)

    @property
    def memory_utilization(self) -> float:
        if self.memory_capacity_mib == 0:
            return 0.0
        return round(100.0 * self.memory_usage_mib / self.memory_capacity_mib, 1)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["cpuUtilization"] = self.cpu_utilization
        payload["memoryUtilization"] = self.memory_utilization
        payload["podCount"] = len(self.pod_names)
        return payload


@dataclass
class Namespace:
    name: str
    status: str = "Active"
    labels: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Deployment:
    name: str
    namespace: str
    replicas: int
    ready_replicas: int
    available_replicas: int
    image: str
    revision: int
    strategy: str = "RollingUpdate"
    cpu_request_millicores: int = 100
    memory_request_mib: int = 128
    labels: dict[str, str] = field(default_factory=dict)
    selector: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ReplicaSet:
    name: str
    namespace: str
    deployment: str
    replicas: int
    ready_replicas: int
    revision: int
    image: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Pod:
    name: str
    namespace: str
    deployment: str
    replica_set: str
    node: str
    phase: PodPhase
    ready: bool
    restarts: int
    cpu_usage_millicores: int
    memory_usage_mib: int
    cpu_request_millicores: int
    memory_request_mib: int
    image: str
    revision: int
    role: Literal["stable", "canary"] = "stable"
    created_at: str = field(default_factory=isoformat)

    @property
    def cpu_utilization(self) -> float:
        if self.cpu_request_millicores == 0:
            return 0.0
        return round(100.0 * self.cpu_usage_millicores / self.cpu_request_millicores, 1)

    @property
    def memory_utilization(self) -> float:
        if self.memory_request_mib == 0:
            return 0.0
        return round(100.0 * self.memory_usage_mib / self.memory_request_mib, 1)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["cpuUtilization"] = self.cpu_utilization
        payload["memoryUtilization"] = self.memory_utilization
        return payload


@dataclass
class Service:
    name: str
    namespace: str
    type: str
    cluster_ip: str
    ports: list[dict[str, Any]]
    selector: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class HorizontalPodAutoscaler:
    name: str
    namespace: str
    target_deployment: str
    min_replicas: int
    max_replicas: int
    target_cpu_utilization: int
    current_replicas: int
    desired_replicas: int
    current_cpu_utilization: float
    last_scale_time: str | None = None
    scale_up_stabilization_seconds: int = 0
    scale_down_stabilization_seconds: int = 8

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class PodDisruptionBudget:
    name: str
    namespace: str
    min_available: int
    selector: dict[str, str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RolloutState:
    status: RolloutStatus = "idle"
    strategy: RolloutStrategy | None = None
    deployment: str | None = None
    namespace: str | None = None
    from_revision: int | None = None
    to_revision: int | None = None
    from_image: str | None = None
    to_image: str | None = None
    progress_percent: int = 0
    canary_weight: int = 0
    message: str = "No rollout in progress"
    started_at: str | None = None
    updated_pods: int = 0
    total_pods: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DrainState:
    status: Literal["idle", "draining", "completed"] = "idle"
    node: str | None = None
    evicted_pods: int = 0
    remaining_pods: int = 0
    message: str = "No node drain in progress"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TrafficState:
    spike_active: bool = False
    target_deployment: str | None = None
    requests_per_second: float = 420.0
    baseline_rps: float = 420.0
    remaining_seconds: int = 0
    message: str = "Traffic is at baseline"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
