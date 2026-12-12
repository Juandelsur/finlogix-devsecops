# FinLogix Austral SpA — Plataforma LogixPortal / LogixPay-API

Rediseño seguro en AWS con Infraestructura como Código y flujo DevSecOps.

## Estructura

```
backend/            API REST en Go (LogixPay-API)
frontend/            Sitio estático (LogixPortal)
infra/               Plantillas CloudFormation (base, auditoría y aplicación) y código de la Lambda de rotación
.github/workflows/   Pipelines de CI/CD
scripts/             Scripts auxiliares
docs/evidencias/     Evidencias de la entrega
```

## Stacks de CloudFormation

| Stack | Plantilla | Ciclo de vida | Contenido |
|---|---|---|---|
| `finlogix-base` | `infra/base.yaml` | Permanente | Bucket del código de las Lambda (`finlogix-codigo-<cuenta>`): versionado, cifrado, sin acceso público y con política que exige TLS. |
| `finlogix-auditoria` | `infra/auditoria.yaml` | Permanente | Bucket y trail de CloudTrail. Se mantiene separado de lo que audita. |
| `finlogix` | `infra/template.yaml` | Se destruye y recrea | La aplicación: red, ALB, WAF, instancias, Cognito, secretos, buckets de la aplicación y la Lambda de rotación. |

El pipeline despliega `finlogix-base` y luego `finlogix`; `finlogix-auditoria` se despliega aparte. `finlogix` importa el nombre del bucket de código desde `finlogix-base`, por lo que ese stack no puede eliminarse mientras `finlogix` exista. `scripts/destruir.sh` elimina únicamente `finlogix`. Como los servicios pueden entregar logs después de vaciar un bucket, si la eliminación queda en `DELETE_FAILED` el script vacía de nuevo y reintenta, hasta tres veces.

## Rotación del client secret de Cognito

El app client de Cognito admite dos secretos activos a la vez. Una Lambda (`infra/lambda/rotacion_cognito/`) rota el secreto en Secrets Manager cada 30 días, sin cortar el servicio:

1. **createSecret**: genera un secreto nuevo (`AWSPENDING`). Si quedó un secreto sobrante de Cognito, no rota mientras alguna instancia use una versión distinta de la vigente.
2. **setSecret**: agrega el secreto nuevo al app client (libera antes el cupo si ya hay dos).
3. **testSecret**: `InitiateAuth` con un usuario inexistente. Con un `SECRET_HASH` correcto Cognito responde `Incorrect username or password`; con uno incorrecto, `Unable to verify secret hash`.
4. **finishSecret**: promueve la versión a `AWSCURRENT` y reinvoca la función de forma asíncrona para propagar.

La propagación espera a que el stack `finlogix` y el ASG estén estables (con un tiempo acotado; si no se liberan, aborta sin tocar el ASG). Luego lanza una instancia de reemplazo antes de terminar cada instancia vieja (`SetDesiredCapacity` y `TerminateInstanceInAutoScalingGroup`; `StartInstanceRefresh` está denegado por una SCP del Lab). Cada instancia se marca con la etiqueta `finlogix:secret-version`. El secreto anterior se elimina de Cognito solo si todas las instancias están marcadas con la versión nueva y el secreto nuevo vuelve a pasar la verificación; en caso contrario se conserva y queda registrado en CloudWatch Logs (`/aws/lambda/finlogix-rotacion-cognito`).

El secreto de CloudFormation se crea con un valor de arranque (`GenerateSecretString`) y nunca se vuelve a escribir desde la plantilla, por lo que una actualización del stack no revierte el secreto rotado. CloudFormation no espera la primera rotación (medido en `docs/evidencias/6r3/07_cfn_espera_primera_rotacion.txt`): las instancias aguardan por sí mismas a que exista el secreto vigente antes de arrancar el backend. Evidencias en `docs/evidencias/6r3/`.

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

## Control de acceso por grupo

`GET /api/v1/liquidaciones` acepta el parámetro opcional `titular`. El grupo proviene de Cognito (claim `cognito:groups` del access token).

| Solicitud | transportistas | clientes | auditores |
|---|---|---|---|
| Sin `titular` | 200, solo las propias | 200, solo las propias | 200, todas |
| `titular` = su propio usuario | 200, las propias | 200, las propias | 200, las propias |
| `titular` = otro usuario | 403 `{"error":"acceso_denegado"}` | 403 `{"error":"acceso_denegado"}` | 200, solo las de ese titular |
| Sin token, token inválido o revocado | 401 | 401 | 401 |

Cada 403 se registra como evento de auditoría (`evento=acceso_denegado`, solicitante, grupos y titular pedido); el registro no incluye el token.

## Protección perimetral (AWS WAF)

Un Web ACL regional (`finlogix-waf`, acción por defecto Allow, 1139 de 1500 WCU) se asocia al ALB y evalúa las solicitudes antes de que lleguen a los contenedores. Reglas en orden:

| # | Regla | Función | Acción |
|---|---|---|---|
| 1 | `AWSManagedRulesAmazonIpReputationList` | IP con mala reputación | Block (403) |
| 2 | `AWSManagedRulesCommonRuleSet` | OWASP general, incluido XSS | Block (403) |
| 3 | `AWSManagedRulesKnownBadInputsRuleSet` | Entradas maliciosas conocidas (Log4j, etc.) | Block (403) |
| 4 | `AWSManagedRulesSQLiRuleSet` | Inyección SQL | Block (403) |
| 5 | `LimiteIntentosLogin` | Más de 10 solicitudes por IP en 60 s a `/api/v1/auth/login` | Block (429, `{"error":"demasiados_intentos"}`) |

La regla de frecuencia complementa, no sustituye, la protección de Cognito contra fuerza bruta. Los logs del WAF se entregan al bucket `aws-waf-logs-finlogix-<cuenta>` (cifrado, sin acceso público, solo TLS) con los headers `authorization` y `cookie` ocultos. `scripts/destruir.sh` lo vacía junto con los demás buckets del stack. Evidencias en `docs/evidencias/6r2/`.

## Pipeline DevSecOps

En `.github/workflows/devsecops.yml`, cada gate bloquea al siguiente (push a `main`, pull request hacia `main` o manual).

Un job inicial, **Detectar cambios**, compara el commit del evento contra el commit del **último despliegue exitoso** en el environment `produccion` (historial de deployments de GitHub; si no hay ninguno o no se puede consultar, se ejecuta el flujo completo) y determina si se modificó `backend/`, `frontend/`, `infra/` o `.github/workflows/`. **Gitleaks** y **Checkov** se ejecutan siempre. Los pasos 3 a 6 (pruebas, build & scan, publicar y desplegar) se ejecutan solo si hubo cambios en esas rutas; de lo contrario quedan como omitidos (*skipped*), el run termina en verde y no se solicita aprobación. En ejecuciones manuales, o si no hay un commit base utilizable, se ejecuta el flujo completo.

1. **Gitleaks** — secretos en todo el historial de git. Bloquea si encuentra cualquier secreto.
2. **Checkov** — IaC (`cloudformation`, `dockerfile`, `github_actions`). Bloquea ante cualquier check fallido; las excepciones se suprimen una por una, en el archivo correspondiente, con un comentario que las justifica.
3. **Pruebas** (tras 1 y 2) — `go vet` y `go test ./...` del backend, y `ruff` y las pruebas unitarias (`unittest`) de la Lambda de rotación. Bloquea si el código no compila, no pasa el linter o falla algún test.
4. **Build & scan** (tras 3) — construye las imágenes de backend y frontend para `linux/amd64` y las escanea con Trivy (vulnerabilidades y secretos, severidad `CRITICAL`). Bloquea ante cualquier hallazgo `CRITICAL` con parche disponible; los reportes quedan como artefactos del run.
5. **Publicar** (tras 4, solo en push a `main`) — publica en GHCR exactamente las imágenes que pasaron el escaneo de Trivy (sin reconstruirlas), etiquetadas con el SHA del commit y `latest`.
6. **Desplegar** (tras 5, solo en push a `main`, `environment: produccion`) — requiere **aprobación manual** de `Juandelsur` antes de ejecutarse (revisión del environment en GitHub); los secretos de AWS viven únicamente en ese environment, no en el repositorio. Una vez aprobado:
   - Despliega el stack permanente `finlogix-base`, empaqueta la Lambda de rotación (`rotacion.py`) y la sube a su bucket de código con el SHA del commit en la clave.
   - Ejecuta `aws cloudformation deploy` sobre el stack `finlogix` (con `CodigoRotacionS3Key` apuntando a ese paquete), con `ImagenBackend`/`ImagenFrontend` apuntando a las imágenes recién publicadas con la etiqueta del SHA del commit, y con `CertificadoArn` tomado de la variable `CERTIFICADO_ARN` del environment `produccion`. Los demás parámetros tienen valor por defecto, por lo que el job puede crear el stack desde cero. Al importar un certificado nuevo (`scripts/certificado.sh`) se actualiza la variable con `gh variable set CERTIFICADO_ARN --env produccion --body <arn>`.
   - La actualización gradual del Auto Scaling Group nunca baja de 2 instancias en servicio (lanza la instancia de reemplazo y espera su señal antes de retirar la antigua).
   - Registra el despliegue en `s3://finlogix-artefactos-<cuenta>/deployments/<sha>/`: la plantilla desplegada, los reportes de Trivy del run y un resumen (`resumen.json`) con commit, run id/URL, actor, fecha UTC y el digest de cada imagen publicada.
   - Corre una **prueba de humo** por HTTPS contra el DNS del ALB: `/` y `/health` deben responder `200`, `/api/v1/liquidaciones` sin token debe responder `401`. El job falla si alguna no se cumple.
   - Un solo despliegue a la vez: si llega un push nuevo mientras uno está en curso, el siguiente espera en cola (no se cancela el que está corriendo).

## Protección de los buckets frente a las instancias

Las políticas de los cinco buckets (artefactos, logs de la aplicación, logs de WAF, código en `finlogix-base` y auditoría en `finlogix-auditoria`) niegan `s3:DeleteBucket`, `s3:DeleteObjectVersion` y `s3:PutBucketPolicy` a las sesiones originadas en las instancias (`aws:userid` = `<RoleId de LabRole>:i-*` y `:finlogix-carga-*`). Los servicios (ELB, WAF, CloudTrail, S3 server access logs) y el pipeline no se ven afectados. Los stacks permanentes se actualizan por CLI; el de auditoría debe desplegarse con `--tags Proyecto=FinLogix` para conservar su etiqueta.

## Zonas de disponibilidad durante los reemplazos

La Lambda de rotación retira la instancia antigua de la misma zona que el reemplazo más reciente; si no existe y retirarla dejaría dos instancias nuevas en una zona, retira la nueva redundante sin reducir la capacidad para que el ASG relance en la otra zona. En la actualización gradual de CloudFormation no existe un ajuste que fije la zona del reemplazo; ver `docs/evidencias/6r3d/resumen.md`.
