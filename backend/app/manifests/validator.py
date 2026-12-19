"""Parse and validate Kubernetes YAML manifests against production rules."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

REQUIRED_KINDS = {
    "Namespace",
    "Deployment",
    "Service",
    "Ingress",
    "ConfigMap",
    "HorizontalPodAutoscaler",
    "PodDisruptionBudget",
    "NetworkPolicy",
}


def default_manifest_dir() -> Path:
    env_dir = os.environ.get("K8S_MANIFEST_DIR")
    if env_dir:
        return Path(env_dir)
    return Path(__file__).resolve().parents[3] / "k8s"


def load_documents(manifest_dir: Path | None = None) -> list[dict[str, Any]]:
    directory = manifest_dir or default_manifest_dir()
    documents: list[dict[str, Any]] = []
    if not directory.exists():
        return documents
    for path in sorted(directory.glob("*.yaml")):
        with path.open("r", encoding="utf-8") as handle:
            for document in yaml.safe_load_all(handle):
                if not document:
                    continue
                document["_source"] = path.name
                documents.append(document)
    return documents


def _containers(deployment: dict[str, Any]) -> list[dict[str, Any]]:
    return (
        deployment.get("spec", {})
        .get("template", {})
        .get("spec", {})
        .get("containers", [])
    )


def _pod_security(deployment: dict[str, Any]) -> dict[str, Any]:
    return (
        deployment.get("spec", {})
        .get("template", {})
        .get("spec", {})
        .get("securityContext", {})
        or {}
    )


def _finding(
    rule_id: str,
    severity: str,
    resource: str,
    message: str,
    passed: bool,
    source: str | None = None,
) -> dict[str, Any]:
    return {
        "id": rule_id,
        "severity": severity,
        "resource": resource,
        "message": message,
        "passed": passed,
        "source": source,
    }


def audit_manifests(manifest_dir: Path | None = None) -> dict[str, Any]:
    directory = manifest_dir or default_manifest_dir()
    documents = load_documents(directory)
    findings: list[dict[str, Any]] = []

    kinds_present = {doc.get("kind") for doc in documents}
    for kind in sorted(REQUIRED_KINDS):
        present = kind in kinds_present
        findings.append(
            _finding(
                f"kind.{kind}",
                "error" if not present else "info",
                kind,
                f"{kind} manifest is present" if present else f"Missing required {kind} manifest",
                present,
            )
        )

    deployments = [doc for doc in documents if doc.get("kind") == "Deployment"]
    hpas = [doc for doc in documents if doc.get("kind") == "HorizontalPodAutoscaler"]
    pdbs = [doc for doc in documents if doc.get("kind") == "PodDisruptionBudget"]
    services = [doc for doc in documents if doc.get("kind") == "Service"]
    network_policies = [doc for doc in documents if doc.get("kind") == "NetworkPolicy"]

    hpa_targets = {
        hpa.get("spec", {}).get("scaleTargetRef", {}).get("name")
        for hpa in hpas
    }
    pdb_selectors = [pdb.get("spec", {}).get("selector", {}).get("matchLabels", {}) for pdb in pdbs]

    for deployment in deployments:
        name = deployment.get("metadata", {}).get("name", "unknown")
        source = deployment.get("_source")
        resource = f"Deployment/{name}"
        containers = _containers(deployment)
        pod_sec = _pod_security(deployment)
        labels = (
            deployment.get("spec", {})
            .get("template", {})
            .get("metadata", {})
            .get("labels", {})
        )

        findings.append(
            _finding(
                "deploy.replicas",
                "warning",
                resource,
                "Deployment declares at least two replicas"
                if int(deployment.get("spec", {}).get("replicas") or 0) >= 2
                else "Deployment should run at least two replicas for availability",
                int(deployment.get("spec", {}).get("replicas") or 0) >= 2,
                source,
            )
        )

        strategy = deployment.get("spec", {}).get("strategy", {})
        rolling = strategy.get("type") == "RollingUpdate"
        findings.append(
            _finding(
                "deploy.rollingUpdate",
                "warning",
                resource,
                "Deployment uses RollingUpdate strategy" if rolling else "Deployment should use RollingUpdate",
                rolling,
                source,
            )
        )

        non_root = bool(pod_sec.get("runAsNonRoot"))
        findings.append(
            _finding(
                "security.runAsNonRoot",
                "error",
                resource,
                "Pod securityContext.runAsNonRoot is enabled"
                if non_root
                else "Pod must set securityContext.runAsNonRoot: true",
                non_root,
                source,
            )
        )

        for container in containers:
            cname = container.get("name", "container")
            cresource = f"{resource}:{cname}"
            has_readiness = bool(container.get("readinessProbe"))
            has_liveness = bool(container.get("livenessProbe"))
            resources = container.get("resources") or {}
            has_requests = bool((resources.get("requests") or {}).get("cpu")) and bool(
                (resources.get("requests") or {}).get("memory")
            )
            has_limits = bool((resources.get("limits") or {}).get("cpu")) and bool(
                (resources.get("limits") or {}).get("memory")
            )
            csec = container.get("securityContext") or {}
            no_priv_esc = csec.get("allowPrivilegeEscalation") is False
            drop_all = "ALL" in ((csec.get("capabilities") or {}).get("drop") or [])
            image = str(container.get("image") or "")
            pinned = bool(image) and not image.endswith(":latest") and ":" in image

            findings.extend(
                [
                    _finding(
                        "probe.readiness",
                        "error",
                        cresource,
                        "Readiness probe is configured" if has_readiness else "Container is missing a readinessProbe",
                        has_readiness,
                        source,
                    ),
                    _finding(
                        "probe.liveness",
                        "error",
                        cresource,
                        "Liveness probe is configured" if has_liveness else "Container is missing a livenessProbe",
                        has_liveness,
                        source,
                    ),
                    _finding(
                        "resources.requests",
                        "error",
                        cresource,
                        "CPU and memory requests are set" if has_requests else "Container must declare CPU and memory requests",
                        has_requests,
                        source,
                    ),
                    _finding(
                        "resources.limits",
                        "error",
                        cresource,
                        "CPU and memory limits are set" if has_limits else "Container must declare CPU and memory limits",
                        has_limits,
                        source,
                    ),
                    _finding(
                        "security.allowPrivilegeEscalation",
                        "error",
                        cresource,
                        "Privilege escalation is disabled"
                        if no_priv_esc
                        else "Container must set allowPrivilegeEscalation: false",
                        no_priv_esc,
                        source,
                    ),
                    _finding(
                        "security.dropAll",
                        "warning",
                        cresource,
                        "All Linux capabilities are dropped" if drop_all else "Container should drop ALL capabilities",
                        drop_all,
                        source,
                    ),
                    _finding(
                        "image.pinned",
                        "warning",
                        cresource,
                        f"Image tag is pinned ({image})" if pinned else "Image should use an explicit version tag",
                        pinned,
                        source,
                    ),
                ]
            )

        has_hpa = name in hpa_targets
        findings.append(
            _finding(
                "hpa.coverage",
                "error",
                resource,
                "HorizontalPodAutoscaler targets this Deployment"
                if has_hpa
                else "Deployment is missing a HorizontalPodAutoscaler",
                has_hpa,
                source,
            )
        )

        pdb_match = any(
            selector and all(labels.get(key) == value for key, value in selector.items())
            for selector in pdb_selectors
        )
        findings.append(
            _finding(
                "pdb.coverage",
                "error",
                resource,
                "PodDisruptionBudget selects this Deployment"
                if pdb_match
                else "Deployment is missing a matching PodDisruptionBudget",
                pdb_match,
                source,
            )
        )

    for hpa in hpas:
        name = hpa.get("metadata", {}).get("name", "unknown")
        api_version = hpa.get("apiVersion")
        findings.append(
            _finding(
                "hpa.v2",
                "error",
                f"HorizontalPodAutoscaler/{name}",
                "HPA uses autoscaling/v2" if api_version == "autoscaling/v2" else "HPA must use autoscaling/v2",
                api_version == "autoscaling/v2",
                hpa.get("_source"),
            )
        )
        metrics = hpa.get("spec", {}).get("metrics") or []
        findings.append(
            _finding(
                "hpa.metrics",
                "error",
                f"HorizontalPodAutoscaler/{name}",
                "HPA declares resource metrics" if metrics else "HPA must declare at least one metric",
                bool(metrics),
                hpa.get("_source"),
            )
        )

    service_names = {svc.get("metadata", {}).get("name") for svc in services}
    for deployment in deployments:
        name = deployment.get("metadata", {}).get("name")
        findings.append(
            _finding(
                "service.coverage",
                "warning",
                f"Deployment/{name}",
                "A Service exposes this Deployment" if name in service_names else "No Service matches this Deployment name",
                name in service_names,
                deployment.get("_source"),
            )
        )

    findings.append(
        _finding(
            "network.defaultDeny",
            "warning",
            "NetworkPolicy",
            "A default-deny NetworkPolicy is present"
            if any(not (np.get("spec", {}).get("podSelector") or {}) for np in network_policies)
            else "Namespace should include a default-deny NetworkPolicy",
            any(not (np.get("spec", {}).get("podSelector") or {}) for np in network_policies),
        )
    )

    ingresses = [doc for doc in documents if doc.get("kind") == "Ingress"]
    for ingress in ingresses:
        tls = bool(ingress.get("spec", {}).get("tls"))
        findings.append(
            _finding(
                "ingress.tls",
                "warning",
                f"Ingress/{ingress.get('metadata', {}).get('name')}",
                "Ingress terminates TLS" if tls else "Ingress should configure TLS",
                tls,
                ingress.get("_source"),
            )
        )

    passed = [item for item in findings if item["passed"]]
    failed = [item for item in findings if not item["passed"]]
    errors = [item for item in failed if item["severity"] == "error"]
    warnings = [item for item in failed if item["severity"] == "warning"]
    score = round(100.0 * len(passed) / len(findings), 1) if findings else 0.0

    sanitized_docs = []
    for document in documents:
        clone = dict(document)
        clone.pop("_source", None)
        sanitized_docs.append(
            {
                "kind": document.get("kind"),
                "name": document.get("metadata", {}).get("name"),
                "namespace": document.get("metadata", {}).get("namespace"),
                "source": document.get("_source"),
                "apiVersion": document.get("apiVersion"),
            }
        )

    raw_files = []
    if directory.exists():
        for path in sorted(directory.glob("*.yaml")):
            raw_files.append({"name": path.name, "content": path.read_text(encoding="utf-8")})

    return {
        "directory": str(directory),
        "fileCount": len(raw_files),
        "resourceCount": len(documents),
        "score": score,
        "passed": len(passed),
        "failed": len(failed),
        "errors": len(errors),
        "warnings": len(warnings),
        "status": "pass" if not errors else "fail",
        "findings": findings,
        "resources": sanitized_docs,
        "files": raw_files,
    }
