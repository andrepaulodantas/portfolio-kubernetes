"""Kubernetes manifest audit tests against the repository k8s/ directory."""

from pathlib import Path

from app.manifests.validator import REQUIRED_KINDS, audit_manifests, load_documents

K8S_DIR = Path(__file__).resolve().parents[2] / "k8s"


def test_required_manifest_kinds_exist() -> None:
    documents = load_documents(K8S_DIR)
    kinds = {document["kind"] for document in documents}
    missing = REQUIRED_KINDS - kinds
    assert not missing, f"Missing kinds: {missing}"


def test_manifest_audit_passes_best_practices() -> None:
    report = audit_manifests(K8S_DIR)
    failed_errors = [
        finding
        for finding in report["findings"]
        if not finding["passed"] and finding["severity"] == "error"
    ]
    assert report["status"] == "pass", failed_errors
    assert report["errors"] == 0
    assert report["score"] >= 95
    assert report["fileCount"] >= 8


def test_deployments_define_probes_and_limits() -> None:
    documents = load_documents(K8S_DIR)
    deployments = [document for document in documents if document["kind"] == "Deployment"]
    assert deployments
    for deployment in deployments:
        containers = deployment["spec"]["template"]["spec"]["containers"]
        for container in containers:
            assert "readinessProbe" in container
            assert "livenessProbe" in container
            assert container["resources"]["requests"]["cpu"]
            assert container["resources"]["limits"]["memory"]
            assert container["securityContext"]["allowPrivilegeEscalation"] is False
