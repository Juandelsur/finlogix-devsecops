# Prueba 1 - Bloqueo shift-left en el pipeline

| Caso | Via | Control que bloqueo | Check o regla | Resultado esperado | Resultado obtenido | Run ID | Hora UTC |
|---|---|---|---|---|---|---|---|
| A. Regla SSH 22/tcp desde 0.0.0.0/0 en SgApp | Push a main (438db3a) | Checkov (gate IaC) | CKV_AWS_24, recurso AWS::EC2::SecurityGroup.SgApp, infra/template.yaml:225-254 (regla en 241-245) | Falla Checkov; no corren Pruebas, Build y escaneo, Publicar ni Desplegar; el stack no cambia | Checkov fallo; los 4 jobs posteriores omitidos; sin eventos nuevos en el stack finlogix | 48543332888 | 2026-12-10T12:13:24Z |
| A (revert). Eliminacion de la regla | Push a main (a0aa9b2) | Ninguno (todos los gates en verde) | Checkov 0 fallos, Gitleaks sin hallazgos, Trivy sin CRITICAL | Pipeline en verde, despliegue con aprobacion manual y prueba de humo OK | Todos los jobs en success; despliegue aprobado; stack UPDATE_COMPLETE; humo: / 200, /health 200, /api/v1/liquidaciones 401 | 48543530405 | inicio 2026-12-10T12:14:33Z; fin 2026-12-10T12:29:14Z |
| B1. Credencial con formato de llave de acceso AWS (inventada) | git push de la rama prueba/secreto-simulado | GitHub Push Protection | GH013, Amazon AWS Access Key ID y Secret Access Key (config/prueba-secreto.ini:2-3) | Push rechazado | Push rechazado; no se eludio; mensaje en parteB_push_protection.md | no aplica (no llego a ejecutarse un run) | 2026-12-10T12:29:39Z |
| B2. Secreto generico de alta entropia (inventado) | Pull request #1 hacia main (3b1a0c1) | Gitleaks (gate de secretos) | generic-api-key, config/prueba-secreto.ini:2 | Falla Gitleaks; jobs posteriores omitidos | Gitleaks fallo (1 hallazgo); Pruebas, Build y escaneo, Publicar y Desplegar omitidos; PR cerrado sin fusionar y rama eliminada | 48546204717 | 2026-12-10T12:30:04Z |
| C. Imagen base con CVE CRITICAL (nginx-unprivileged:1.27-alpine, Alpine 3.21.3) | Pull request #2 hacia main (rama prueba/imagen-vulnerable) | Trivy (gate de imagenes, severidad CRITICAL) | brotli-libs CVE-2026-111497 (1.1.0-r2, corregida en 1.1.1-r0); libcrypto3 y libssl3 CVE-2026-31789 (3.3.3-r0, corregida en 3.3.7-r0) | Falla Build y escaneo; no se publica ni se despliega | Trivy fallo (3 CRITICAL); Gitleaks, Checkov y Pruebas en verde; Publicar y Desplegar omitidos; PR cerrado sin fusionar y rama eliminada en local y remoto | 48694879991 | 2026-12-11T02:01:45Z |

## Verificaciones de cierre

- Gitleaks sobre el historial de main (17 commits): sin hallazgos.
- El commit del secreto (3b1a0c1) no esta en ninguna rama; la rama prueba/secreto-simulado fue eliminada en local y remoto.
- Ultimo run de main antes de las evidencias: 48543530405, success.

Detalle: parteC en ../6r1/prueba1_parteC.md; parteA_checkov.md, parteB_push_protection.md, parteB_gitleaks.md.
