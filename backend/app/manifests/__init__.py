"""Live Kubernetes manifest inspection and validation."""

from .validator import audit_manifests

__all__ = ["audit_manifests"]
