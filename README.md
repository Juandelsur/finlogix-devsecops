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

## Pipeline DevSecOps

En `.github/workflows/devsecops.yml`, cada gate bloquea al siguiente (push a `main`, pull request hacia `main` o manual):

1. **Gitleaks** — secretos en todo el historial de git. Bloquea si encuentra cualquier secreto.
2. **Checkov** — IaC (`cloudformation`, `dockerfile`, `github_actions`). Bloquea ante cualquier check fallido; las excepciones se suprimen una por una, en el archivo correspondiente, con un comentario que las justifica.
3. **Pruebas** (tras 1 y 2) — `go vet` y `go test ./...` del backend. Bloquea si el código no compila, no pasa `vet` o falla algún test.
4. **Build & scan** (tras 3) — construye las imágenes de backend y frontend para `linux/amd64` y las escanea con Trivy (vulnerabilidades y secretos, severidad `CRITICAL`). Bloquea ante cualquier hallazgo `CRITICAL` con parche disponible; los reportes quedan como artefactos del run.
5. **Publicar** (tras 4, solo en push a `main`) — publica en GHCR exactamente las imágenes que pasaron el escaneo de Trivy (sin reconstruirlas), etiquetadas con el SHA del commit y `latest`.
