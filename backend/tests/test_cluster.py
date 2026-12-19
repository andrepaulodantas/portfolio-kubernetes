"""Cluster engine reconciliation tests."""

from app.cluster.engine import ClusterEngine


def test_bootstrap_creates_ready_topology() -> None:
    engine = ClusterEngine(seed=1)
    snapshot = engine.snapshot()
    assert snapshot["cluster"]["name"] == "prod-east-1"
    assert snapshot["summary"]["nodesTotal"] == 4
    assert snapshot["summary"]["podsRunning"] >= 15
    assert len(snapshot["deployments"]) == 6
    assert len(snapshot["hpas"]) == 2
    checkout = next(item for item in snapshot["deployments"] if item["name"] == "checkout-api")
    assert checkout["replicas"] == 4
    assert checkout["ready_replicas"] == 4


def test_pods_are_placed_on_worker_nodes() -> None:
    engine = ClusterEngine(seed=2)
    workers = {node.name for node in engine.nodes.values() if node.role == "worker"}
    for pod in engine.pods.values():
        assert pod.node in workers
        assert pod.phase == "Running"
        assert pod.ready is True
