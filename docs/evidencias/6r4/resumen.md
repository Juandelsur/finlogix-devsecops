# Iteración 6R-4: recreación del stack `finlogix` desde cero

Fecha de ejecución: 12 de diciembre de 2026. Todas las horas son UTC.

## Cambio previo en el pipeline

El job `desplegar` no podía crear el stack: `CertificadoArn` no tiene valor por defecto y se conservaba el del stack existente. Ahora se toma de la variable `CERTIFICADO_ARN` del environment `produccion` (commit `514599e`). La clave del paquete de la Lambda y las imágenes ya las calculaba el job, y los demás parámetros tienen valor por defecto. `scripts/destruir.sh` omite además los buckets ya eliminados, para poder reintentar.

## Línea de tiempo

| Hora | Hito |
|---|---|
| 03:30:01 | Última sincronización del respaldo, fuera del repositorio |
| 03:31:30 | Inicio de `destruir.sh` (servicio disponible por última vez a las 03:31:40) |
| 03:31:53 | El sondeo registra el servicio caído |
| 03:33:59 | `BucketLogs` queda en `DELETE_FAILED` (objetos entregados tras el vaciado) |
| 03:34:48 | Segundo intento de `destruir.sh` |
| 03:34:57 | Stack en `DELETE_COMPLETE` (fin del script: 03:35:24) |
| 03:35:39 | Push del commit `514599e` |
| 03:38:54 | Gates, build, escaneo y publicación de imágenes terminados |
| 03:38:55 | El job `desplegar` queda esperando aprobación |
| 13:06:39 | Aprobado; el runner inicia el job |
| 13:06:47 | Comienza la creación del stack |
| 13:07:29 | Primera rotación del client secret terminada |
| 13:07:30 | Secreto original de Cognito eliminado |
| 13:07:47 | Lanzamiento de las dos instancias |
| 13:09:37 | Stack en `CREATE_COMPLETE` |
| 13:10:04 | Prueba de humo del pipeline exitosa (`/` 200, `/health` 200, `/api/v1/liquidaciones` 401) |
| 13:10:05 | Fin del job |
| 13:12:08 | Alta de los tres usuarios |
| 13:26 a 13:29 | Registro de contraseña y MFA de cada usuario |

## RTO de reconstrucción

| Tramo | Desde → hasta | Duración | ¿Cuenta? |
|---|---|---|---|
| A. Destrucción, push, gates, build y publicación | 03:31:30 → 03:38:54 | 7 min 24 s | Sí |
| B. Espera de aprobación | 03:38:54 → 13:06:39 | 9 h 27 min 45 s | No |
| C. Despliegue hasta el servicio disponible | 13:06:39 → 13:10:04 | 3 min 25 s | Sí |

**RTO de reconstrucción completa (A + C): 10 min 49 s.** Tiempo de reloj entre el inicio de la destrucción y el servicio disponible: 9 h 38 min 34 s.

Duración del job `desplegar`: 3 min 26 s. Creación del stack en CloudFormation: 2 min 50 s.

Alcance de la cifra:

- La pausa excluida se debe a la ausencia del operador: el equipo local se suspendió y las credenciales del Lab vencieron. No es tiempo de reconstrucción del sistema.
- Es un valor compuesto por dos tramos medidos, no una ejecución continua.
- En un incidente real debe sumarse el tiempo que tarde una persona en aprobar el despliegue.
- "Servicio disponible" significa que el portal y la API responden. Los usuarios de Cognito se pierden al recrear el stack y deben registrarse de nuevo (contraseña y MFA); ese tiempo no está incluido.
- El sondeo local vio el primer 200 a las 13:10:09. Usamos la prueba de humo del pipeline como hito.

## Resultados

| Verificación | Resultado |
|---|---|
| Creación desde cero por el pipeline | Correcta, sin eventos fallidos |
| `finlogix-base` y `finlogix-auditoria` | Sin actualizaciones (mismas fechas que la línea base). El bucket de código recibió el paquete de la Lambda del nuevo commit |
| CloudTrail | `IsLogging: true` |
| Certificado de ACM | `ISSUED`, asociado al ALB nuevo |
| Targets de frontend y backend | Dos instancias `healthy` en cada uno |
| AWS WAF | `finlogix-waf` asociado al ALB nuevo |
| Instancias con el secreto vigente | Ambas con la etiqueta de la versión `AWSCURRENT` |
| Secreto original de Cognito | Retirado; queda solo el vigente |
| Alta de usuarios | Tres usuarios creados en el User Pool nuevo |
| Registro de usuarios (`acceso.py`) | Tres usuarios en `CONFIRMED`, con contraseña propia y MFA TOTP |
| Prueba de extremo a extremo (`e2e.sh`) | 25 de 25 casos correctos |

El DNS del ALB cambia al recrear el stack: ahora es `finlogix-alb-532088394.us-east-1.elb.amazonaws.com`.

## Incidencias

- El primer borrado terminó en `DELETE_FAILED`: el ALB y el registro de acceso de S3 entregaron 3 objetos a `finlogix-logs` después del vaciado.
- Esos 3 objetos (2 logs del ALB y 1 de acceso a S3, entregados entre 03:31:38 y 03:32:13) se eliminaron sin respaldo en el segundo intento. Se generaron durante la destrucción; el respaldo de las 03:30:01 está completo para lo anterior.

## Corrección posterior: carrera de `destruir.sh`

Causa: el ALB, AWS WAF y S3 pueden entregar logs entre el vaciado del bucket y su eliminación. Ahora, si el stack queda en `DELETE_FAILED`, el script vacía de nuevo y repite la eliminación, hasta tres intentos; con cualquier otro estado se detiene. Se probó con un `aws` simulado (`10_destruir_reintento_simulado.txt`); no se ha vuelto a ejecutar contra AWS. Los objetos que lleguen después del respaldo se siguen eliminando sin copia.

## Comandos de verificación

```bash
aws cloudformation describe-stacks --stack-name finlogix --query 'Stacks[0].[StackStatus,CreationTime]' --output text
aws cloudformation describe-stack-events --stack-name finlogix --query "StackEvents[?LogicalResourceId=='finlogix'].[Timestamp,ResourceStatus]" --output text
aws secretsmanager describe-secret --secret-id finlogix/cognito/app-client-secret --query "[VersionIdsToStages,Tags[?starts_with(Key,'finlogix:')]]"
aws ec2 describe-instances --filters Name=tag:aws:autoscaling:groupName,Values=finlogix-asg-app Name=instance-state-name,Values=running --query "Reservations[].Instances[].[InstanceId,Tags[?Key=='finlogix:secret-version']|[0].Value]" --output text
/opt/homebrew/bin/bash scripts/e2e.sh
```

## Evidencias

| Archivo | Contenido |
|---|---|
| `00_respaldo_listado_sha256.txt` | Listado y SHA-256 del respaldo |
| `01_estado_previo.txt` | Línea base antes de destruir |
| `02_destruccion.txt`, `02_sondeo_destruccion.csv` | Salida de la destrucción y sondeo de disponibilidad |
| `03_estado_tras_destruccion.txt` | Stacks permanentes y certificado tras destruir |
| `04_pipeline_creacion.txt` | Tiempos del pipeline y eventos del stack |
| `05_sondeo_recreacion.csv` | Sondeo de disponibilidad durante la creación |
| `06_rotacion_al_crear.txt` | Rotación inmediata al crear el stack |
| `07_verificacion_posterior.txt` | Estado tras la recreación |
| `08_usuarios_alta.txt` | Alta de usuarios, sin contraseñas |
| `09_e2e_salida.txt` | Salida de `e2e.sh` contra el stack recreado |
| `10_destruir_reintento_simulado.txt` | Prueba simulada del reintento de `destruir.sh` |
| `captura_cloudformation_eventos.png` | Consola de CloudFormation: `finlogix` en `CREATE_COMPLETE` (10:09:37 UTC-3) |
| `captura_portal_auditor.png` | Portal en el ALB nuevo con sesión de `auditor01`: las 6 liquidaciones |
