# Prueba 1, parte C: el pipeline se detiene por una vulnerabilidad CRITICAL

- Rama: prueba/imagen-vulnerable (desde main), cambio en frontend/Dockerfile: base `nginxinc/nginx-unprivileged:1.27-alpine` (la anterior a la iteracion 3), sin el bloque `apk` de actualizacion. Se conserva `USER nginx` para no activar CKV_DOCKER_3 de Checkov; la imagen ya ejecutaba como ese usuario.
- Pull request: https://github.com/Juandelsur/finlogix-devsecops/pull/2
- Run: https://github.com/Juandelsur/finlogix-devsecops/actions/runs/48694879991
- Hora UTC: PR abierto 2026-12-11T02:01:43Z; run iniciado 2026-12-11T02:01:45Z, terminado 2026-12-11T02:03:51Z.

## Resultado por job

| Job | Resultado |
|---|---|
| Gitleaks | success |
| Checkov | success |
| Detectar cambios | success |
| Pruebas backend | success |
| Build y escaneo (Trivy) | **failure** |
| Publicar en GHCR | skipped |
| Desplegar en produccion | skipped |

## CVE CRITICAL detectadas en el frontend (Alpine 3.21.3)

| Paquete | CVE | Version instalada | Version corregida |
|---|---|---|---|
| brotli-libs | CVE-2026-111497 | 1.1.0-r2 | 1.1.1-r0 |
| libcrypto3 | CVE-2026-31789 | 3.3.3-r0 | 3.3.7-r0 |
| libssl3 | CVE-2026-31789 | 3.3.3-r0 | 3.3.7-r0 |

Total: 3 (CRITICAL: 3). La imagen del backend: 0 vulnerabilidades.

Salida literal de Trivy: trivy-frontend-parteC.txt (reporte del artefacto `trivy-reports` del run).

## Cierre

PR #2 cerrado sin fusionar; rama prueba/imagen-vulnerable eliminada en local y remoto.
