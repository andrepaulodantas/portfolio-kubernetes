"""Rolling update, canary, rollback, and node drain tests."""

import pytest

from app.cluster.engine import ClusterEngine


def test_rolling_update_replaces_all_pods() -> None:
    engine = ClusterEngine(seed=5)
    engine.start_rollout("RollingUpdate", "checkout-api", "payments")
    for _ in range(12):
        engine.tick()
        if engine.rollout.status == "completed":
            break
    deployment = engine.deployments["payments/checkout-api"]
    assert engine.rollout.status == "completed"
    assert deployment.image.endswith("2.8.2")
    pods = engine._pods_for("payments", "checkout-api")
    assert pods
    assert all(pod.revision == deployment.revision for pod in pods)


def test_canary_rollout_and_rollback() -> None:
    engine = ClusterEngine(seed=6)
    original_image = engine.deployments["payments/checkout-api"].image
    engine.start_rollout("Canary", "checkout-api", "payments")
    engine.tick()
    canaries = [pod for pod in engine._pods_for("payments", "checkout-api") if pod.role == "canary"]
    assert canaries
    engine.rollback_rollout()
    deployment = engine.deployments["payments/checkout-api"]
    assert engine.rollout.status == "rolled_back"
    assert deployment.image == original_image
    assert all(pod.role == "stable" for pod in engine._pods_for("payments", "checkout-api"))


def test_canary_promote() -> None:
    engine = ClusterEngine(seed=8)
    engine.start_rollout("Canary", "checkout-api", "payments")
    engine.tick()
    engine.promote_canary()
    deployment = engine.deployments["payments/checkout-api"]
    assert engine.rollout.status == "completed"
    assert deployment.image.endswith("2.8.2")
    assert all(pod.role == "stable" for pod in engine._pods_for("payments", "checkout-api"))


def test_node_drain_reschedules_pods() -> None:
    engine = ClusterEngine(seed=9)
    node_name = "ip-10-0-2-21"
    original = [pod.name for pod in engine.pods.values() if pod.node == node_name]
    assert original
    engine.start_drain(node_name)
    for _ in range(40):
        engine.tick()
        if engine.drain.status == "completed":
            break
    assert engine.nodes[node_name].unschedulable is True
    remaining = [pod for pod in engine.pods.values() if pod.node == node_name]
    assert remaining == []
    assert engine.drain.status == "completed"


def test_cannot_drain_control_plane() -> None:
    engine = ClusterEngine(seed=10)
    with pytest.raises(ValueError):
        engine.start_drain("ip-10-0-1-12")
