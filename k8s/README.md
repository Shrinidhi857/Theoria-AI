# Theoria AI — AWS EKS Backend + Vercel Frontend Deployment

Production-ready Kubernetes manifests and container definitions for deploying the **Theoria AI Backend** on **Amazon EKS**, paired with the **React + Vite Frontend** hosted on **Vercel**.

---

## Architecture Overview

| Component | Hosting | Source | Internal Service | Port |
|---|---|---|---|---|
| **Backend API + AI Engine** | AWS EKS (`Deployment/theoria-backend`) | `backend/` (`app.main:app`, FastAPI + Manim + FFmpeg + gTTS) | `ClusterIP` `theoria-backend` | `8000` |
| **Backend Ingress** | AWS ALB Ingress (`Ingress/theoria-backend-ingress`) | `k8s/ingress/ingress.yaml` | Public ALB (HTTPS) | `443` / `80` |
| **Frontend SPA** | **Vercel** (managed externally) | `frontend/` (React 19 + TypeScript + Vite) | Calls ALB URL (`api.theoria.example.com`) | `443` |
| **Relational DB** | External AWS RDS PostgreSQL | — (managed externally) | `DATABASE_URL` Secret | `5432` |
| **Knowledge Graph** | External Neo4j AuraDB | — (managed externally) | `NEO4J_URI` Secret | `7687` |
| **Video Object Storage** | External AWS S3 | — (managed externally) | `AWS_S3_BUCKET` + Keys | `443` |

> **Important:**
> - PostgreSQL and Neo4j are **not** deployed inside the Kubernetes cluster.
> - Frontend is deployed on **Vercel**, not inside Kubernetes.
> - `theoria-backend` uses a `ClusterIP` service exposed exclusively through the AWS ALB Ingress (`api.theoria.example.com`).

---

## Directory Layout

```text
k8s/
├── namespace.yaml          # Dedicated `theoria-ai` namespace
├── service-account.yaml    # Backend ServiceAccount (IRSA-ready)
├── configmap.yaml          # Non-sensitive runtime configuration (including Vercel CORS)
├── secrets.yaml.example    # Template for sensitive credentials (do not commit real secrets)
├── backend/
│   ├── deployment.yaml     # FastAPI + Manim Deployment with probes, limits, graceful shutdown
│   ├── service.yaml        # Internal ClusterIP service on port 8000
│   └── hpa.yaml            # HorizontalPodAutoscaler (2–6 replicas)
├── ingress/
│   └── ingress.yaml        # AWS Load Balancer Controller Ingress (HTTPS + 300s idle timeout)
├── kustomization.yaml      # Kustomize entrypoint + ECR image override
└── README.md               # This guide
```

---

## Prerequisites

1. **AWS EKS Cluster** with:
   - [AWS Load Balancer Controller](https://kubernetes-sigs.github.io/aws-load-balancer-controller/) installed (`ingressClassName: alb`).
   - Kubernetes Metrics Server installed (for `HorizontalPodAutoscaler`).
   - Network connectivity from EKS worker nodes to your **AWS RDS PostgreSQL** security group (`5432`) and outbound HTTPS (`443`) to Google Gemini, Google OAuth, gTTS, AWS S3, and Neo4j AuraDB.
2. **Amazon ECR Repository**:
   - `<AWS_ACCOUNT_ID>.dkr.ecr.<REGION>.amazonaws.com/theoria-ai/backend`
3. **AWS ACM Certificate** for your backend API domain (e.g. `api.theoria.example.com`).

---

## 1. Build and Push Backend Image to Amazon ECR

```bash
aws ecr get-login-password --region <REGION> | \
  docker login --username AWS --password-stdin <AWS_ACCOUNT_ID>.dkr.ecr.<REGION>.amazonaws.com

docker build -t <AWS_ACCOUNT_ID>.dkr.ecr.<REGION>.amazonaws.com/theoria-ai/backend:<TAG> ./backend
docker push <AWS_ACCOUNT_ID>.dkr.ecr.<REGION>.amazonaws.com/theoria-ai/backend:<TAG>
```

---

## 2. Configure Environment, CORS, and Ingress

1. **Update `k8s/configmap.yaml`**:
   - Set `BACKEND_CORS_ORIGINS` to your Vercel production/preview URL(s) as a JSON array string, e.g. `'["https://your-app.vercel.app","https://theoria.example.com"]'`.
   - Set `AWS_S3_BUCKET`, `AWS_REGION`, and optional `AWS_S3_CUSTOM_DOMAIN`.
2. **Update `k8s/ingress/ingress.yaml`**:
   - Replace `alb.ingress.kubernetes.io/certificate-arn` with your ACM certificate ARN.
   - Replace `host: api.theoria.example.com` with your API domain.
3. **Update `k8s/kustomization.yaml`**:
   - Update the `images:` section with your AWS Account ID, region, and image tag.
4. **Update `k8s/service-account.yaml`** (if using IRSA):
   - Replace `eks.amazonaws.com/role-arn` with your IAM role ARN.

---

## 3. Create Kubernetes Secret (Never Commit Real Values)

```bash
kubectl apply -f k8s/namespace.yaml

# Option A: Create directly from your production env file
kubectl create secret generic theoria-secrets \
  --namespace theoria-ai \
  --from-env-file=backend/.env \
  --dry-run=client -o yaml | kubectl apply -f -

# Option B: Copy template, edit locally (gitignored), and apply
cp k8s/secrets.yaml.example k8s/secrets.yaml
# Edit k8s/secrets.yaml with real production credentials
kubectl apply -f k8s/secrets.yaml
```

> **Note on S3 Uploads:** `backend/app/services/s3_service.py` checks `AWS_S3_BUCKET`, `AWS_ACCESS_KEY_ID`, and `AWS_SECRET_ACCESS_KEY`. Ensure all three are configured so rendered videos persist to S3 across multi-replica pods.

---

## 4. Deploy Backend to EKS

```bash
kubectl apply -k k8s/
```

Verify rollout and health:

```bash
kubectl -n theoria-ai get pods,svc,ingress,hpa
kubectl -n theoria-ai rollout status deployment/theoria-backend
kubectl -n theoria-ai logs -l app.kubernetes.io/name=theoria-backend --tail=100
```

---

## 5. Configure Vercel Frontend Environment Variables

In your **Vercel Project Settings -> Environment Variables** (Root Directory: `frontend`):

| Variable | Value |
|---|---|
| `VITE_API_BASE_URL` | `https://api.theoria.example.com/api/v1` |
| `VITE_BACKEND_SERVER_URL` | `https://api.theoria.example.com` |
| `VITE_GOOGLE_CLIENT_ID` | Your Google OAuth 2.0 Client ID |

Also add your Vercel domain (`https://your-app.vercel.app`) to:
- Google Cloud Console **Authorized JavaScript origins** (for Google OAuth)
- `BACKEND_CORS_ORIGINS` in `k8s/configmap.yaml`

---

## 6. Seed the Neo4j Knowledge Graph (One-Time)

```bash
kubectl -n theoria-ai exec -it deploy/theoria-backend -- python -m scripts.seed_knowledge_graph
```

---

## 7. Continuous Integration (`.github/workflows/ci.yml`)

GitHub Actions automatically runs on pushes and pull requests to `main`, `master`, and `develop`:
- **`backend-test`**: Starts a `postgres:16-alpine` service container, installs Manim/FFmpeg system dependencies, and runs `pytest tests/ -v`.
- **`frontend-test`**: Runs `npm ci`, `npm run typecheck`, `npm run build`, and advisory `npm run lint` in `frontend/`.
- **`k8s-validate`**: Renders `kubectl kustomize k8s/` and validates Kubernetes schemas with `kubeconform`.
- **`docker-build`**: Verifies `backend/Dockerfile` builds cleanly with Buildx.
