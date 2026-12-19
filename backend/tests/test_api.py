"""HTTP API contract tests."""

from fastapi.testclient import TestClient

from app.cluster.engine import reset_engine_for_tests
from app.main import app

client = TestClient(app)


def setup_function() -> None:
    reset_engine_for_tests()


def test_health() -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_cluster_snapshot_shape() -> None:
    response = client.get("/api/cluster")
    assert response.status_code == 200
    payload = response.json()
    for key in ("cluster", "summary", "nodes", "pods", "deployments", "hpas", "events", "rollout"):
        assert key in payload


def test_topology_includes_node_pods() -> None:
    response = client.get("/api/cluster/topology")
    assert response.status_code == 200
    nodes = response.json()["nodes"]
    assert nodes
    assert "pods" in nodes[0]


def test_traffic_spike_endpoint() -> None:
    response = client.post("/api/actions/traffic-spike", json={"deployment": "checkout-api", "duration_seconds": 12})
    assert response.status_code == 200
    assert response.json()["traffic"]["spike_active"] is True


def test_rollout_and_rollback_endpoints() -> None:
    started = client.post(
        "/api/actions/rollout",
        json={"strategy": "Canary", "deployment": "checkout-api", "namespace": "payments"},
    )
    assert started.status_code == 200
    rolled = client.post("/api/actions/rollback")
    assert rolled.status_code == 200
    assert rolled.json()["rollout"]["status"] == "rolled_back"


def test_manifest_audit_endpoint() -> None:
    response = client.get("/api/manifests/audit")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "pass"
    assert payload["resources"]
    assert payload["files"]
