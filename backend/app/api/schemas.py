"""Request payloads for cluster operations."""

from pydantic import BaseModel, Field


class TrafficSpikeRequest(BaseModel):
    deployment: str = Field(default="checkout-api")
    duration_seconds: int = Field(default=24, ge=8, le=90)


class RolloutRequest(BaseModel):
    strategy: str = Field(default="RollingUpdate")
    deployment: str = Field(default="checkout-api")
    namespace: str = Field(default="payments")


class DrainRequest(BaseModel):
    node: str = Field(default="ip-10-0-2-21")


class UncordonRequest(BaseModel):
    node: str
