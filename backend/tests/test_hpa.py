"""Horizontal Pod Autoscaler controller tests."""

from app.cluster.engine import ClusterEngine


def test_traffic_spike_raises_cpu_and_scales_checkout_api() -> None:
    engine = ClusterEngine(seed=3)
    baseline = engine.deployments["payments/checkout-api"].replicas
    engine.start_traffic_spike("checkout-api", duration_seconds=20)
    for _ in range(8):
        engine.tick()
    hpa = engine.hpas["payments/checkout-api"]
    deployment = engine.deployments["payments/checkout-api"]
    assert hpa.current_cpu_utilization > hpa.target_cpu_utilization
    assert deployment.replicas > baseline
    assert deployment.replicas <= hpa.max_replicas
    assert hpa.desired_replicas >= deployment.replicas or deployment.replicas == hpa.max_replicas


def test_hpa_respects_max_replicas() -> None:
    engine = ClusterEngine(seed=4)
    hpa = engine.hpas["payments/checkout-api"]
    engine.start_traffic_spike("checkout-api", duration_seconds=30)
    for _ in range(20):
        engine.tick()
    assert engine.deployments["payments/checkout-api"].replicas <= hpa.max_replicas
