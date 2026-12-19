# KubePulse

Kubernetes cluster topology, HPA autoscaling, and progressive rollout control plane with production-ready manifests and a Helm chart.

![KubePulse operations console](docs/screenshot.png)

## Overview

KubePulse is an operations console for inspecting a live Kubernetes cluster model, watching Horizontal Pod Autoscaler decisions, and driving RollingUpdate or Canary rollouts. The FastAPI control plane keeps an in-memory cluster of nodes, namespaces, Deployments, ReplicaSets, Pods, Services, HPAs, and PodDisruptionBudgets. A Next.js console renders topology, utilization, rollout progress, and a live event stream. The repository also ships lintable Kubernetes YAML and a Helm chart for deploying the API and console.

## Architecture

```mermaid
flowchart LR
  Operator[Operator] --> Console[Next.js Console]
  Console --> API[FastAPI Control Plane]
  API --> Engine[Cluster Reconciliation Engine]
  Engine --> HPA[HPA Controller]
  Engine --> Rollout[RollingUpdate / Canary Controller]
  Engine --> Drain[Node Drain Simulator]
  API --> Audit[YAML Manifest Auditor]
  Audit --> Manifests[k8s/ Manifests]
  Helm[helm/kubepulse] --> Manifests
```

The console polls `/api/cluster` every second. Operator actions post to `/api/actions/*`. The auditor reads the YAML in `k8s/` and scores probes, resource limits, non-root security context, HPA coverage, PodDisruptionBudgets, and NetworkPolicy.

## Kubernetes manifests and Helm

`k8s/` contains the deployable control-plane resources:

- Namespace with restricted Pod Security labels
- ConfigMap for cluster and rollout settings
- Deployments for the API and console with readiness and liveness probes, CPU/memory requests and limits, and a non-root security context
- ClusterIP Services and an NGINX Ingress with TLS
- HorizontalPodAutoscaler v2 objects for both workloads
- PodDisruptionBudgets
- Default-deny and workload NetworkPolicies
- ServiceAccounts with token automount disabled

`helm/kubepulse/` packages the same resources as a Helm chart (`Chart.yaml`, `values.yaml`, and templates). Install with:

```bash
helm upgrade --install kubepulse ./helm/kubepulse --namespace kubepulse --create-namespace
```

Apply the raw manifests with:

```bash
kubectl apply -f k8s/
```

## Tech stack

| Layer | Technology |
| --- | --- |
| Console | Next.js App Router, TypeScript, Tailwind CSS |
| Control plane | Python 3.11+, FastAPI, Uvicorn |
| Cluster model | In-memory reconciliation, HPA v2 math, rollout and drain loops |
| Manifest audit | PyYAML parser with best-practice rules |
| Packaging | Kubernetes YAML, Helm 3, Docker Compose |
| CI | GitHub Actions: pytest and `npm run build` / lint |

## Local setup

Requirements: Python 3.11+, Node.js 20+, and npm.

```bash
chmod +x scripts/start.sh
./scripts/start.sh
```

The script creates `backend/.venv`, installs Python and Node dependencies, then starts:

- API: [http://localhost:8000/docs](http://localhost:8000/docs)
- Console: [http://localhost:3000](http://localhost:3000)

### Manual start

```bash
python3 -m venv backend/.venv
source backend/.venv/bin/activate
pip install -r backend/requirements.txt
cd backend && uvicorn app.main:app --reload --port 8000
```

```bash
cd frontend
npm install
NEXT_PUBLIC_API_URL=http://localhost:8000 npm run dev
```

### Tests and production build

```bash
cd backend && pytest -q
cd frontend && npm run lint && npm run build
```

### Docker Compose

```bash
docker compose up --build
```

## Console operations

- Inspect node, Deployment, and Pod topology with live CPU and memory utilization.
- Trigger a traffic spike on `checkout-api` and watch the HPA raise replica counts.
- Start a RollingUpdate or Canary rollout, promote the canary, or roll back.
- Drain a worker node and follow eviction events in the live stream.
- Open the Manifests tab to audit the YAML in `k8s/`.

## Author

André Paulo Dantas de Araújo
