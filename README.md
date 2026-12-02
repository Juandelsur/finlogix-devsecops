# FinLogix Austral SpA — Plataforma LogixPortal / LogixPay-API

Rediseño seguro en AWS con Infraestructura como Código y flujo DevSecOps.

## Estructura

```
backend/            API REST en Go (LogixPay-API)
frontend/            Sitio estático (LogixPortal)
infra/               Plantillas CloudFormation
.github/workflows/   Pipelines de CI/CD
scripts/             Scripts auxiliares
docs/evidencias/     Evidencias de la entrega
```

## Ejecución local

```bash
cp .env.example .env   # completar si corresponde
docker compose up --build -d
docker compose ps

curl -i localhost:8000/                      # frontend (LogixPortal)
curl -i localhost:8000/health                # backend
curl -i localhost:8000/api/v1/liquidaciones  # 401 sin token

docker compose down
```

`edge` (puerto `127.0.0.1:8000`) imita, solo en local, las reglas de enrutamiento del ALB: `/health` y `/api/*` van al backend, el resto al frontend. `backend` y `frontend` no publican puertos propios.
