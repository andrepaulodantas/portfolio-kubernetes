"""KubePulse FastAPI application entrypoint."""

from __future__ import annotations

import os

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.cluster.engine import start_background_ticker


@asynccontextmanager
async def lifespan(_app: FastAPI):
    start_background_ticker(interval_seconds=1.0)
    yield


app = FastAPI(
    title="KubePulse",
    description="Kubernetes cluster topology, HPA autoscaling, and progressive rollout control plane",
    version="1.0.0",
    lifespan=lifespan,
)

origins = [
    origin.strip()
    for origin in os.environ.get(
        "CORS_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000",
    ).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)


@app.get("/")
def root() -> dict[str, str]:
    return {"name": "KubePulse", "docs": "/docs", "health": "/api/health"}
