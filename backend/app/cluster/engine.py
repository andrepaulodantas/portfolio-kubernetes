"""In-memory Kubernetes cluster state, metrics, and reconciliation loops."""

from __future__ import annotations

import math
import random
import threading
import time
import uuid
from collections import deque
from typing import Any

from .models import (
    ClusterEvent,
    Deployment,
    DrainState,
    HorizontalPodAutoscaler,
    Namespace,
    Node,
    Pod,
    PodDisruptionBudget,
    ReplicaSet,
    RolloutState,
    Service,
    TrafficState,
    isoformat,
)


class ClusterEngine:
    """Simulates a production cluster with HPA, rollouts, and node drains."""

    def __init__(self, seed: int = 31) -> None:
        self._lock = threading.RLock()
        self._rng = random.Random(seed)
        self._event_seq = 0
        self._pod_seq = 0
        self._tick = 0
        self.cluster_name = "prod-east-1"
        self.cluster_version = "v1.31.2"
        self.region = "us-east-1"
        self.nodes: dict[str, Node] = {}
        self.namespaces: dict[str, Namespace] = {}
        self.deployments: dict[str, Deployment] = {}
        self.replica_sets: dict[str, ReplicaSet] = {}
        self.pods: dict[str, Pod] = {}
        self.services: dict[str, Service] = {}
        self.hpas: dict[str, HorizontalPodAutoscaler] = {}
        self.pdbs: dict[str, PodDisruptionBudget] = {}
        self.events: deque[ClusterEvent] = deque(maxlen=200)
        self.rollout = RolloutState()
        self.drain = DrainState()
        self.traffic = TrafficState()
        self._cpu_history: deque[dict[str, Any]] = deque(maxlen=60)
        self._replica_history: deque[dict[str, Any]] = deque(maxlen=60)
        self._scale_down_hold: dict[str, int] = {}
        self._bootstrap()

    def _key(self, namespace: str, name: str) -> str:
        return f"{namespace}/{name}"

    def _next_event_id(self) -> str:
        self._event_seq += 1
        return f"evt-{self._event_seq:05d}"

    def _emit(
        self,
        reason: str,
        message: str,
        involved_object: str,
        namespace: str | None = None,
        event_type: str = "Normal",
    ) -> None:
        event = ClusterEvent(
            id=self._next_event_id(),
            timestamp=isoformat(),
            type=event_type,  # type: ignore[arg-type]
            reason=reason,
            message=message,
            involved_object=involved_object,
            namespace=namespace,
        )
        self.events.appendleft(event)

    def _bootstrap(self) -> None:
        self.nodes = {
            "ip-10-0-1-12": Node(
                name="ip-10-0-1-12",
                role="control-plane",
                status="Ready",
                zone="us-east-1a",
                instance_type="m6i.xlarge",
                cpu_capacity_millicores=4000,
                memory_capacity_mib=16384,
            ),
            "ip-10-0-2-21": Node(
                name="ip-10-0-2-21",
                role="worker",
                status="Ready",
                zone="us-east-1a",
                instance_type="m6i.xlarge",
                cpu_capacity_millicores=4000,
                memory_capacity_mib=16384,
            ),
            "ip-10-0-2-34": Node(
                name="ip-10-0-2-34",
                role="worker",
                status="Ready",
                zone="us-east-1b",
                instance_type="m6i.xlarge",
                cpu_capacity_millicores=4000,
                memory_capacity_mib=16384,
            ),
            "ip-10-0-2-47": Node(
                name="ip-10-0-2-47",
                role="worker",
                status="Ready",
                zone="us-east-1c",
                instance_type="m6i.xlarge",
                cpu_capacity_millicores=4000,
                memory_capacity_mib=16384,
            ),
        }
        self.namespaces = {
            "payments": Namespace("payments", labels={"team": "payments", "env": "production"}),
            "kubepulse": Namespace("kubepulse", labels={"app.kubernetes.io/name": "kubepulse"}),
            "observability": Namespace("observability", labels={"team": "sre"}),
        }

        workloads = [
            ("payments", "checkout-api", 4, "ghcr.io/acme/checkout-api:2.8.1", 400, 512, 12),
            ("payments", "ledger-worker", 3, "ghcr.io/acme/ledger-worker:1.14.0", 300, 384, 7),
            ("payments", "payments-web", 3, "ghcr.io/acme/payments-web:4.2.0", 220, 256, 9),
            ("kubepulse", "kubepulse-api", 3, "ghcr.io/andrepaulodantas/kubepulse-api:1.0.0", 250, 256, 3),
            ("kubepulse", "kubepulse-console", 2, "ghcr.io/andrepaulodantas/kubepulse-console:1.0.0", 150, 192, 3),
            ("observability", "metrics-scraper", 2, "ghcr.io/acme/metrics-scraper:0.9.4", 180, 192, 5),
        ]
        for namespace, name, replicas, image, cpu, memory, revision in workloads:
            self._create_deployment(namespace, name, replicas, image, cpu, memory, revision)

        self.services = {
            "payments/checkout-api": Service(
                name="checkout-api",
                namespace="payments",
                type="ClusterIP",
                cluster_ip="10.96.12.41",
                ports=[{"name": "http", "port": 8080, "targetPort": 8080}],
                selector={"app": "checkout-api"},
            ),
            "payments/payments-web": Service(
                name="payments-web",
                namespace="payments",
                type="ClusterIP",
                cluster_ip="10.96.12.58",
                ports=[{"name": "http", "port": 80, "targetPort": 3000}],
                selector={"app": "payments-web"},
            ),
            "kubepulse/kubepulse-api": Service(
                name="kubepulse-api",
                namespace="kubepulse",
                type="ClusterIP",
                cluster_ip="10.96.20.10",
                ports=[{"name": "http", "port": 8000, "targetPort": 8000}],
                selector={"app": "kubepulse-api"},
            ),
            "kubepulse/kubepulse-console": Service(
                name="kubepulse-console",
                namespace="kubepulse",
                type="ClusterIP",
                cluster_ip="10.96.20.11",
                ports=[{"name": "http", "port": 3000, "targetPort": 3000}],
                selector={"app": "kubepulse-console"},
            ),
        }

        self.hpas = {
            "payments/checkout-api": HorizontalPodAutoscaler(
                name="checkout-api",
                namespace="payments",
                target_deployment="checkout-api",
                min_replicas=4,
                max_replicas=12,
                target_cpu_utilization=65,
                current_replicas=4,
                desired_replicas=4,
                current_cpu_utilization=58.0,
            ),
            "kubepulse/kubepulse-api": HorizontalPodAutoscaler(
                name="kubepulse-api",
                namespace="kubepulse",
                target_deployment="kubepulse-api",
                min_replicas=3,
                max_replicas=10,
                target_cpu_utilization=70,
                current_replicas=3,
                desired_replicas=3,
                current_cpu_utilization=36.0,
            ),
        }
        self.pdbs = {
            "payments/checkout-api": PodDisruptionBudget(
                name="checkout-api",
                namespace="payments",
                min_available=2,
                selector={"app": "checkout-api"},
            ),
            "kubepulse/kubepulse-api": PodDisruptionBudget(
                name="kubepulse-api",
                namespace="kubepulse",
                min_available=2,
                selector={"app": "kubepulse-api"},
            ),
        }
        self._refresh_metrics(initial=True)
        self._emit(
            "ClusterReady",
            "Control plane prod-east-1 is serving traffic across three availability zones",
            "Cluster/prod-east-1",
        )
        self._record_history()

    def _create_deployment(
        self,
        namespace: str,
        name: str,
        replicas: int,
        image: str,
        cpu: int,
        memory: int,
        revision: int,
    ) -> None:
        key = self._key(namespace, name)
        labels = {"app": name}
        self.deployments[key] = Deployment(
            name=name,
            namespace=namespace,
            replicas=replicas,
            ready_replicas=replicas,
            available_replicas=replicas,
            image=image,
            revision=revision,
            cpu_request_millicores=cpu,
            memory_request_mib=memory,
            labels=labels,
            selector=labels,
        )
        rs_name = f"{name}-{revision:04d}ab"
        self.replica_sets[self._key(namespace, rs_name)] = ReplicaSet(
            name=rs_name,
            namespace=namespace,
            deployment=name,
            replicas=replicas,
            ready_replicas=replicas,
            revision=revision,
            image=image,
        )
        for _ in range(replicas):
            self._schedule_pod(namespace, name, rs_name, image, revision, cpu, memory)

    def _worker_nodes(self, include_unschedulable: bool = False) -> list[Node]:
        nodes = [
            node
            for node in self.nodes.values()
            if node.role == "worker" and node.status != "NotReady"
        ]
        if not include_unschedulable:
            nodes = [node for node in nodes if not node.unschedulable]
        return nodes

    def _pick_node(self) -> Node:
        candidates = self._worker_nodes()
        if not candidates:
            candidates = self._worker_nodes(include_unschedulable=True)
        candidates.sort(key=lambda node: (len(node.pod_names), node.cpu_usage_millicores))
        return candidates[0]

    def _schedule_pod(
        self,
        namespace: str,
        deployment: str,
        replica_set: str,
        image: str,
        revision: int,
        cpu: int,
        memory: int,
        role: str = "stable",
        node_name: str | None = None,
    ) -> Pod:
        self._pod_seq += 1
        suffix = uuid.uuid4().hex[:5]
        pod_name = f"{deployment}-{replica_set.split('-')[-1]}-{suffix}"
        node = self.nodes[node_name] if node_name else self._pick_node()
        pod = Pod(
            name=pod_name,
            namespace=namespace,
            deployment=deployment,
            replica_set=replica_set,
            node=node.name,
            phase="Running",
            ready=True,
            restarts=0,
            cpu_usage_millicores=max(8, int(cpu * 0.42)),
            memory_usage_mib=max(16, int(memory * 0.55)),
            cpu_request_millicores=cpu,
            memory_request_mib=memory,
            image=image,
            revision=revision,
            role=role,  # type: ignore[arg-type]
        )
        self.pods[self._key(namespace, pod_name)] = pod
        node.pod_names.append(pod_name)
        return pod

    def _delete_pod(self, pod: Pod) -> None:
        node = self.nodes.get(pod.node)
        if node and pod.name in node.pod_names:
            node.pod_names.remove(pod.name)
        self.pods.pop(self._key(pod.namespace, pod.name), None)

    def _pods_for(self, namespace: str, deployment: str, include_terminating: bool = False) -> list[Pod]:
        pods = [
            pod
            for pod in self.pods.values()
            if pod.namespace == namespace and pod.deployment == deployment
        ]
        if not include_terminating:
            pods = [pod for pod in pods if pod.phase != "Terminating"]
        return pods

    def _sync_deployment_status(self, deployment: Deployment) -> None:
        pods = self._pods_for(deployment.namespace, deployment.name)
        ready = [pod for pod in pods if pod.ready and pod.phase == "Running"]
        deployment.ready_replicas = len(ready)
        deployment.available_replicas = len(ready)
        rs_pods: dict[str, list[Pod]] = {}
        for pod in pods:
            rs_pods.setdefault(pod.replica_set, []).append(pod)
        for replica_set in self.replica_sets.values():
            if replica_set.namespace == deployment.namespace and replica_set.deployment == deployment.name:
                owned = rs_pods.get(replica_set.name, [])
                replica_set.replicas = len(owned)
                replica_set.ready_replicas = len([pod for pod in owned if pod.ready])

    def _average_cpu(self, namespace: str, deployment: str) -> float:
        pods = [pod for pod in self._pods_for(namespace, deployment) if pod.ready]
        if not pods:
            return 0.0
        return round(sum(pod.cpu_utilization for pod in pods) / len(pods), 1)

    def _refresh_metrics(self, initial: bool = False) -> None:
        spike = self.traffic.spike_active
        target = self.traffic.target_deployment
        for pod in self.pods.values():
            if pod.phase != "Running":
                continue
            base_cpu = 0.52 if pod.deployment != "checkout-api" else 0.58
            jitter = self._rng.uniform(-0.04, 0.05)
            load = base_cpu + jitter
            if spike and pod.deployment == target:
                load = min(0.98, 0.88 + self._rng.uniform(-0.03, 0.06))
            elif spike and pod.namespace == "payments":
                load = min(0.82, load + 0.18)
            if self.rollout.status == "progressing" and pod.deployment == self.rollout.deployment:
                load = min(0.9, load + 0.08)
            desired_cpu = int(pod.cpu_request_millicores * load)
            desired_mem = int(pod.memory_request_mib * min(0.94, 0.68 + load * 0.22))
            if initial:
                pod.cpu_usage_millicores = desired_cpu
                pod.memory_usage_mib = desired_mem
            else:
                pod.cpu_usage_millicores = int(pod.cpu_usage_millicores * 0.55 + desired_cpu * 0.45)
                pod.memory_usage_mib = int(pod.memory_usage_mib * 0.7 + desired_mem * 0.3)

        for node in self.nodes.values():
            node_pods = [pod for pod in self.pods.values() if pod.node == node.name and pod.phase == "Running"]
            reserved_cpu = 420 if node.role == "control-plane" else 280
            reserved_mem = 1800 if node.role == "control-plane" else 1600
            node.cpu_usage_millicores = reserved_cpu + sum(pod.cpu_usage_millicores for pod in node_pods)
            node.memory_usage_mib = reserved_mem + sum(pod.memory_usage_mib for pod in node_pods)
            node.pod_names = [pod.name for pod in self.pods.values() if pod.node == node.name]

        for hpa in self.hpas.values():
            hpa.current_cpu_utilization = self._average_cpu(hpa.namespace, hpa.target_deployment)
            deployment = self.deployments[self._key(hpa.namespace, hpa.target_deployment)]
            hpa.current_replicas = deployment.replicas

        if spike:
            self.traffic.requests_per_second = round(1680 + self._rng.uniform(-40, 60), 1)
        else:
            self.traffic.requests_per_second = round(self.traffic.baseline_rps + self._rng.uniform(-18, 22), 1)

    def _reconcile_hpa(self) -> None:
        if self.rollout.status == "progressing" and self.rollout.strategy == "RollingUpdate":
            return
        for hpa in self.hpas.values():
            deployment = self.deployments[self._key(hpa.namespace, hpa.target_deployment)]
            current = max(deployment.replicas, 1)
            metric = max(hpa.current_cpu_utilization, 1.0)
            ratio = metric / hpa.target_cpu_utilization
            desired = math.ceil(current * ratio)
            desired = max(hpa.min_replicas, min(hpa.max_replicas, desired))
            hpa.desired_replicas = desired
            hold_key = self._key(hpa.namespace, hpa.name)

            if desired > current:
                self._scale_deployment(deployment, desired, hpa)
                self._scale_down_hold[hold_key] = hpa.scale_down_stabilization_seconds
            elif desired < current:
                remaining = self._scale_down_hold.get(hold_key, 0)
                if remaining > 0:
                    self._scale_down_hold[hold_key] = remaining - 1
                    continue
                self._scale_deployment(deployment, desired, hpa)
            else:
                if hold_key in self._scale_down_hold and self._scale_down_hold[hold_key] > 0:
                    self._scale_down_hold[hold_key] -= 1

    def _scale_deployment(
        self,
        deployment: Deployment,
        desired: int,
        hpa: HorizontalPodAutoscaler | None = None,
    ) -> None:
        current_pods = self._pods_for(deployment.namespace, deployment.name)
        current = len(current_pods)
        if desired == current:
            deployment.replicas = desired
            return
        active_rs = self._active_replica_set(deployment)
        if desired > current:
            for _ in range(desired - current):
                role = "canary" if self.rollout.strategy == "Canary" and self.rollout.deployment == deployment.name and self._rng.random() < 0.2 else "stable"
                image = deployment.image
                revision = deployment.revision
                rs_name = active_rs.name
                if role == "canary" and self.rollout.to_image:
                    image = self.rollout.to_image
                    revision = self.rollout.to_revision or revision
                self._schedule_pod(
                    deployment.namespace,
                    deployment.name,
                    rs_name,
                    image,
                    revision,
                    deployment.cpu_request_millicores,
                    deployment.memory_request_mib,
                    role=role,
                )
            reason = "SuccessfulRescale"
            message = f"Scaled {deployment.name} from {current} to {desired} replicas"
        else:
            victims = sorted(current_pods, key=lambda pod: (pod.role != "canary", pod.name))
            for pod in victims[: current - desired]:
                self._delete_pod(pod)
            reason = "SuccessfulRescale"
            message = f"Scaled {deployment.name} from {current} to {desired} replicas"
        deployment.replicas = desired
        self._sync_deployment_status(deployment)
        if hpa:
            hpa.current_replicas = desired
            hpa.last_scale_time = isoformat()
            self._emit(
                reason,
                f"New size: {desired}; reason: cpu resource utilization above target"
                if desired > current
                else f"New size: {desired}; reason: all metrics below target",
                f"HorizontalPodAutoscaler/{hpa.name}",
                hpa.namespace,
            )
        self._emit("ScalingReplicaSet", message, f"Deployment/{deployment.name}", deployment.namespace)

    def _active_replica_set(self, deployment: Deployment) -> ReplicaSet:
        matches = [
            replica_set
            for replica_set in self.replica_sets.values()
            if replica_set.namespace == deployment.namespace
            and replica_set.deployment == deployment.name
            and replica_set.revision == deployment.revision
        ]
        if matches:
            return matches[0]
        rs_name = f"{deployment.name}-{deployment.revision:04d}ab"
        replica_set = ReplicaSet(
            name=rs_name,
            namespace=deployment.namespace,
            deployment=deployment.name,
            replicas=0,
            ready_replicas=0,
            revision=deployment.revision,
            image=deployment.image,
        )
        self.replica_sets[self._key(deployment.namespace, rs_name)] = replica_set
        return replica_set

    def _reconcile_rollout(self) -> None:
        if self.rollout.status != "progressing" or not self.rollout.deployment or not self.rollout.namespace:
            return
        deployment = self.deployments[self._key(self.rollout.namespace, self.rollout.deployment)]
        if self.rollout.strategy == "RollingUpdate":
            self._step_rolling_update(deployment)
        elif self.rollout.strategy == "Canary":
            self._step_canary(deployment)

    def _step_rolling_update(self, deployment: Deployment) -> None:
        old_pods = [
            pod
            for pod in self._pods_for(deployment.namespace, deployment.name)
            if pod.revision != self.rollout.to_revision
        ]
        new_pods = [
            pod
            for pod in self._pods_for(deployment.namespace, deployment.name)
            if pod.revision == self.rollout.to_revision
        ]
        total = max(deployment.replicas, 1)
        if old_pods:
            victim = old_pods[0]
            victim.phase = "Terminating"
            victim.ready = False
            self._delete_pod(victim)
            new_rs_name = f"{deployment.name}-{(self.rollout.to_revision or deployment.revision):04d}cd"
            if self._key(deployment.namespace, new_rs_name) not in self.replica_sets:
                self.replica_sets[self._key(deployment.namespace, new_rs_name)] = ReplicaSet(
                    name=new_rs_name,
                    namespace=deployment.namespace,
                    deployment=deployment.name,
                    replicas=0,
                    ready_replicas=0,
                    revision=self.rollout.to_revision or deployment.revision,
                    image=self.rollout.to_image or deployment.image,
                )
            self._schedule_pod(
                deployment.namespace,
                deployment.name,
                new_rs_name,
                self.rollout.to_image or deployment.image,
                self.rollout.to_revision or deployment.revision,
                deployment.cpu_request_millicores,
                deployment.memory_request_mib,
            )
            self._emit(
                "RollingUpdate",
                f"Replaced pod {victim.name} with revision {self.rollout.to_revision}",
                f"Deployment/{deployment.name}",
                deployment.namespace,
            )
        updated = len(
            [
                pod
                for pod in self._pods_for(deployment.namespace, deployment.name)
                if pod.revision == self.rollout.to_revision
            ]
        )
        self.rollout.updated_pods = updated
        self.rollout.total_pods = total
        self.rollout.progress_percent = int(100 * updated / total)
        self.rollout.message = f"Rolling update {updated}/{total} pods to {self.rollout.to_image}"
        self._sync_deployment_status(deployment)
        if updated >= total and not [
            pod
            for pod in self._pods_for(deployment.namespace, deployment.name)
            if pod.revision != self.rollout.to_revision
        ]:
            deployment.image = self.rollout.to_image or deployment.image
            deployment.revision = self.rollout.to_revision or deployment.revision
            self.rollout.status = "completed"
            self.rollout.progress_percent = 100
            self.rollout.message = f"Rolling update complete: {deployment.name} is on {deployment.image}"
            self._emit(
                "RolloutComplete",
                self.rollout.message,
                f"Deployment/{deployment.name}",
                deployment.namespace,
            )

    def _step_canary(self, deployment: Deployment) -> None:
        canary_pods = [
            pod
            for pod in self._pods_for(deployment.namespace, deployment.name)
            if pod.role == "canary"
        ]
        if not canary_pods:
            new_rs_name = f"{deployment.name}-{(self.rollout.to_revision or 0):04d}cn"
            if self._key(deployment.namespace, new_rs_name) not in self.replica_sets:
                self.replica_sets[self._key(deployment.namespace, new_rs_name)] = ReplicaSet(
                    name=new_rs_name,
                    namespace=deployment.namespace,
                    deployment=deployment.name,
                    replicas=0,
                    ready_replicas=0,
                    revision=self.rollout.to_revision or deployment.revision,
                    image=self.rollout.to_image or deployment.image,
                )
            self._schedule_pod(
                deployment.namespace,
                deployment.name,
                new_rs_name,
                self.rollout.to_image or deployment.image,
                self.rollout.to_revision or deployment.revision,
                deployment.cpu_request_millicores,
                deployment.memory_request_mib,
                role="canary",
            )
            deployment.replicas = len(self._pods_for(deployment.namespace, deployment.name))
            self._emit(
                "CanaryStarted",
                f"Canary replica scheduled for {deployment.name} at 20% traffic",
                f"Deployment/{deployment.name}",
                deployment.namespace,
            )
        self.rollout.canary_weight = min(20 + self._tick % 5, 25)
        self.rollout.progress_percent = 35
        self.rollout.updated_pods = len(
            [pod for pod in self._pods_for(deployment.namespace, deployment.name) if pod.role == "canary"]
        )
        self.rollout.total_pods = len(self._pods_for(deployment.namespace, deployment.name))
        self.rollout.message = (
            f"Canary serving {self.rollout.canary_weight}% of traffic on {self.rollout.to_image}"
        )
        self._sync_deployment_status(deployment)

    def _reconcile_drain(self) -> None:
        if self.drain.status != "draining" or not self.drain.node:
            return
        node = self.nodes[self.drain.node]
        remaining = [
            pod
            for pod in list(self.pods.values())
            if pod.node == node.name and pod.phase != "Terminating"
        ]
        if not remaining:
            node.status = "SchedulingDisabled"
            self.drain.status = "completed"
            self.drain.remaining_pods = 0
            self.drain.message = f"Node {node.name} drained and cordoned"
            self._emit("NodeDrainComplete", self.drain.message, f"Node/{node.name}")
            return

        victim = remaining[0]
        pdb = self.pdbs.get(self._key(victim.namespace, victim.deployment))
        ready_count = len(
            [
                pod
                for pod in self._pods_for(victim.namespace, victim.deployment)
                if pod.ready and pod.phase == "Running"
            ]
        )
        if pdb and ready_count <= pdb.min_available:
            self.drain.message = (
                f"Waiting for PodDisruptionBudget {pdb.name}: {ready_count} ready, minAvailable {pdb.min_available}"
            )
            self._emit(
                "DisruptionBlocked",
                self.drain.message,
                f"PodDisruptionBudget/{pdb.name}",
                pdb.namespace,
                event_type="Warning",
            )
            return

        self._delete_pod(victim)
        replacement = self._schedule_pod(
            victim.namespace,
            victim.deployment,
            victim.replica_set,
            victim.image,
            victim.revision,
            victim.cpu_request_millicores,
            victim.memory_request_mib,
            role=victim.role,
        )
        self.drain.evicted_pods += 1
        self.drain.remaining_pods = len(
            [pod for pod in self.pods.values() if pod.node == node.name]
        )
        self.drain.message = f"Evicted {victim.name}; replacement {replacement.name} scheduled on {replacement.node}"
        self._emit("PodEvicted", self.drain.message, f"Pod/{victim.name}", victim.namespace)
        deployment = self.deployments.get(self._key(victim.namespace, victim.deployment))
        if deployment:
            self._sync_deployment_status(deployment)

    def _record_history(self) -> None:
        checkout = self.hpas["payments/checkout-api"]
        self._cpu_history.append(
            {
                "t": self._tick,
                "cpu": checkout.current_cpu_utilization,
                "rps": self.traffic.requests_per_second,
            }
        )
        self._replica_history.append(
            {
                "t": self._tick,
                "replicas": checkout.current_replicas,
                "desired": checkout.desired_replicas,
            }
        )

    def tick(self) -> None:
        with self._lock:
            self._tick += 1
            if self.traffic.spike_active:
                self.traffic.remaining_seconds = max(0, self.traffic.remaining_seconds - 1)
                if self.traffic.remaining_seconds == 0:
                    self.traffic.spike_active = False
                    self.traffic.target_deployment = None
                    self.traffic.message = "Traffic spike ended; HPA is evaluating scale-down"
                    self._emit(
                        "TrafficNormalized",
                        "Checkout request rate returned to baseline",
                        "Service/checkout-api",
                        "payments",
                    )
            self._refresh_metrics()
            self._reconcile_hpa()
            self._reconcile_rollout()
            self._reconcile_drain()
            for deployment in self.deployments.values():
                self._sync_deployment_status(deployment)
            self._record_history()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            nodes = [node.to_dict() for node in self.nodes.values()]
            pods = [pod.to_dict() for pod in self.pods.values()]
            running = [pod for pod in self.pods.values() if pod.phase == "Running" and pod.ready]
            worker_nodes = [node for node in self.nodes.values() if node.role == "worker"]
            cpu_util = 0.0
            mem_util = 0.0
            if worker_nodes:
                cpu_util = round(sum(node.cpu_utilization for node in worker_nodes) / len(worker_nodes), 1)
                mem_util = round(sum(node.memory_utilization for node in worker_nodes) / len(worker_nodes), 1)
            return {
                "cluster": {
                    "name": self.cluster_name,
                    "version": self.cluster_version,
                    "region": self.region,
                    "tick": self._tick,
                },
                "summary": {
                    "nodesReady": len([node for node in self.nodes.values() if node.status == "Ready"]),
                    "nodesTotal": len(self.nodes),
                    "podsRunning": len(running),
                    "podsTotal": len(self.pods),
                    "deployments": len(self.deployments),
                    "cpuUtilization": cpu_util,
                    "memoryUtilization": mem_util,
                    "hpaCount": len(self.hpas),
                    "requestsPerSecond": self.traffic.requests_per_second,
                },
                "nodes": nodes,
                "namespaces": [namespace.to_dict() for namespace in self.namespaces.values()],
                "deployments": [deployment.to_dict() for deployment in self.deployments.values()],
                "replicaSets": [replica_set.to_dict() for replica_set in self.replica_sets.values()],
                "pods": pods,
                "services": [service.to_dict() for service in self.services.values()],
                "hpas": [hpa.to_dict() for hpa in self.hpas.values()],
                "pdbs": [pdb.to_dict() for pdb in self.pdbs.values()],
                "events": [event.to_dict() for event in list(self.events)[:40]],
                "rollout": self.rollout.to_dict(),
                "drain": self.drain.to_dict(),
                "traffic": self.traffic.to_dict(),
                "history": {
                    "cpu": list(self._cpu_history),
                    "replicas": list(self._replica_history),
                },
            }

    def start_traffic_spike(self, deployment: str = "checkout-api", duration_seconds: int = 24) -> dict[str, Any]:
        with self._lock:
            self.traffic.spike_active = True
            self.traffic.target_deployment = deployment
            self.traffic.remaining_seconds = duration_seconds
            self.traffic.message = f"Traffic spike on {deployment}: request rate climbing"
            self._emit(
                "TrafficSpike",
                f"Synthetic load generator increased {deployment} traffic for {duration_seconds}s",
                f"Deployment/{deployment}",
                "payments",
                event_type="Warning",
            )
            self._refresh_metrics()
            return self.traffic.to_dict()

    def start_rollout(
        self,
        strategy: str = "RollingUpdate",
        deployment_name: str = "checkout-api",
        namespace: str = "payments",
    ) -> dict[str, Any]:
        with self._lock:
            if self.rollout.status == "progressing":
                raise ValueError("A rollout is already in progress")
            deployment = self.deployments[self._key(namespace, deployment_name)]
            next_revision = deployment.revision + 1
            image_name, _, tag = deployment.image.partition(":")
            try:
                major, minor, patch = (int(part) for part in tag.split("."))
                next_tag = f"{major}.{minor}.{patch + 1}"
            except ValueError:
                next_tag = f"{tag}-next"
            to_image = f"{image_name}:{next_tag}"
            self.rollout = RolloutState(
                status="progressing",
                strategy=strategy,  # type: ignore[arg-type]
                deployment=deployment_name,
                namespace=namespace,
                from_revision=deployment.revision,
                to_revision=next_revision,
                from_image=deployment.image,
                to_image=to_image,
                progress_percent=5,
                canary_weight=0,
                message=f"{strategy} started for {deployment_name}",
                started_at=isoformat(),
                updated_pods=0,
                total_pods=deployment.replicas,
            )
            self._emit(
                "RolloutStarted",
                f"{strategy} of {deployment_name} from {deployment.image} to {to_image}",
                f"Deployment/{deployment_name}",
                namespace,
            )
            return self.rollout.to_dict()

    def promote_canary(self) -> dict[str, Any]:
        with self._lock:
            if self.rollout.strategy != "Canary" or self.rollout.status != "progressing":
                raise ValueError("No canary rollout is available to promote")
            deployment = self.deployments[self._key(self.rollout.namespace or "payments", self.rollout.deployment or "checkout-api")]
            for pod in self._pods_for(deployment.namespace, deployment.name):
                pod.role = "stable"
                pod.image = self.rollout.to_image or pod.image
                pod.revision = self.rollout.to_revision or pod.revision
            deployment.image = self.rollout.to_image or deployment.image
            deployment.revision = self.rollout.to_revision or deployment.revision
            self.rollout.status = "completed"
            self.rollout.progress_percent = 100
            self.rollout.canary_weight = 100
            self.rollout.message = f"Canary promoted: {deployment.name} is fully on {deployment.image}"
            self._emit("CanaryPromoted", self.rollout.message, f"Deployment/{deployment.name}", deployment.namespace)
            self._sync_deployment_status(deployment)
            return self.rollout.to_dict()

    def rollback_rollout(self) -> dict[str, Any]:
        with self._lock:
            if self.rollout.status not in {"progressing", "completed", "paused"}:
                raise ValueError("No rollout is available to roll back")
            namespace = self.rollout.namespace or "payments"
            deployment_name = self.rollout.deployment or "checkout-api"
            deployment = self.deployments[self._key(namespace, deployment_name)]
            from_image = self.rollout.from_image or deployment.image
            from_revision = self.rollout.from_revision or max(deployment.revision - 1, 1)
            for pod in list(self._pods_for(namespace, deployment_name)):
                if pod.role == "canary" or pod.revision != from_revision:
                    self._delete_pod(pod)
            current = self._pods_for(namespace, deployment_name)
            missing = max(deployment.replicas - len(current), 0)
            active_rs = f"{deployment.name}-{from_revision:04d}ab"
            if self._key(namespace, active_rs) not in self.replica_sets:
                self.replica_sets[self._key(namespace, active_rs)] = ReplicaSet(
                    name=active_rs,
                    namespace=namespace,
                    deployment=deployment.name,
                    replicas=0,
                    ready_replicas=0,
                    revision=from_revision,
                    image=from_image,
                )
            for _ in range(missing):
                self._schedule_pod(
                    namespace,
                    deployment_name,
                    active_rs,
                    from_image,
                    from_revision,
                    deployment.cpu_request_millicores,
                    deployment.memory_request_mib,
                )
            for pod in self._pods_for(namespace, deployment_name):
                pod.image = from_image
                pod.revision = from_revision
                pod.role = "stable"
            deployment.image = from_image
            deployment.revision = from_revision
            deployment.replicas = len(self._pods_for(namespace, deployment_name))
            self._sync_deployment_status(deployment)
            self.rollout.status = "rolled_back"
            self.rollout.progress_percent = 100
            self.rollout.canary_weight = 0
            self.rollout.message = f"Rolled back {deployment_name} to {from_image}"
            self._emit("RolloutRolledBack", self.rollout.message, f"Deployment/{deployment_name}", namespace)
            return self.rollout.to_dict()

    def start_drain(self, node_name: str = "ip-10-0-2-21") -> dict[str, Any]:
        with self._lock:
            if node_name not in self.nodes:
                raise KeyError(f"Unknown node {node_name}")
            node = self.nodes[node_name]
            if node.role == "control-plane":
                raise ValueError("Control-plane nodes cannot be drained from this console")
            node.unschedulable = True
            node.status = "SchedulingDisabled"
            remaining = len([pod for pod in self.pods.values() if pod.node == node_name])
            self.drain = DrainState(
                status="draining",
                node=node_name,
                evicted_pods=0,
                remaining_pods=remaining,
                message=f"Cordoning {node_name} and evicting {remaining} pods",
            )
            self._emit(
                "NodeCordoned",
                f"Node {node_name} marked unschedulable for drain",
                f"Node/{node_name}",
                event_type="Warning",
            )
            return self.drain.to_dict()

    def uncordon(self, node_name: str) -> dict[str, Any]:
        with self._lock:
            if node_name not in self.nodes:
                raise KeyError(f"Unknown node {node_name}")
            node = self.nodes[node_name]
            node.unschedulable = False
            node.status = "Ready"
            if self.drain.node == node_name:
                self.drain = DrainState()
            self._emit("NodeUncordoned", f"Node {node_name} is schedulable again", f"Node/{node_name}")
            return node.to_dict()

    def reset(self) -> dict[str, Any]:
        with self._lock:
            history_seed = self._rng.randint(1, 10_000)
            self.__init__(seed=history_seed)  # type: ignore[misc]
            return self.snapshot()


_ENGINE: ClusterEngine | None = None
_ENGINE_LOCK = threading.Lock()
_TICKER_STARTED = False


def get_engine() -> ClusterEngine:
    global _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is None:
            _ENGINE = ClusterEngine()
        return _ENGINE


def start_background_ticker(interval_seconds: float = 1.0) -> None:
    """Advance the cluster simulation on a daemon thread."""
    global _TICKER_STARTED
    with _ENGINE_LOCK:
        if _TICKER_STARTED:
            return
        _TICKER_STARTED = True

    def _loop() -> None:
        engine = get_engine()
        while True:
            time.sleep(interval_seconds)
            engine.tick()

    thread = threading.Thread(target=_loop, name="kubepulse-ticker", daemon=True)
    thread.start()


def reset_engine_for_tests() -> ClusterEngine:
    global _ENGINE
    with _ENGINE_LOCK:
        _ENGINE = ClusterEngine(seed=7)
        return _ENGINE
