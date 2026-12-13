# Prueba 4: auditoría con CloudTrail

Ventana: 2026-12-11T23:00:00Z a 2026-12-13T02:08:08Z. Horas en UTC; sin fecha completa, `12` y `13` son el día de diciembre de 2026. Fuente: los `.json.gz` del bucket `finlogix-auditoria-693764518517` (trail `finlogix-trail`), leídos sin modificar la infraestructura ni los objetos.

Ocultamos las IP públicas (`<ip-operador>`, `<ip-publica-N>`), la sesión del Lab (`<usuario-lab>`) y el identificador de la llave de acceso temporal (`<access-key-id>`). El ID de cuenta se mantiene.

## Resultado

- La ventana tiene 14.839 eventos de 17 regiones y ninguno queda sin atribuir.
- Los 8 despliegues del pipeline se trazan a un commit registrado en CloudTrail y a un run aprobado.
- El secreto de Cognito lo leyeron los nodos, la Lambda de rotación y CloudFormation, como esperábamos, y además **el operador (24 veces)** y el instance profile (solo en la Prueba 3).
- Hubo cambios de estado fuera del pipeline: del operador (stacks permanentes, capacidad del ASG, pruebas de falla) y de la plataforma del Lab (detención de instancias y políticas IAM).
- Los accesos a objetos del bucket de auditoría no se registran.

## Archivos

| Archivo | Contenido |
|---|---|
| `00_trail.txt` | Configuración del trail |
| `01_validate_logs.txt`, `01_validate_logs_verbose.txt` | `validate-logs` en us-east-1 y us-west-2 |
| `01b_hash_local.txt` | SHA-256 de un log contra su digest, y copia alterada |
| `01c_hash_regiones.txt`, `verificacion_hash_regiones.py` | Hashes y encadenamiento en las 17 regiones |
| `02_eventos.csv`, `02_conteo_actores.txt` | Todos los eventos con su actor (`scripts/cloudtrail_analiza.py`) |
| `03_eventos_clave.json` | 38 registros completos (`extrae_eventos_clave.py`) |
| `04_conteos.txt` | Conteos, errores, secretos y cambios de stack |
| `05_runs_github.txt` | Runs y aprobaciones que respaldan los despliegues |

## Integridad

`validate-logs` dio válidos 28 de 28 digests y 593 de 593 logs en us-east-1, y 28 de 28 y 120 de 120 en us-west-2. En la ventana de la rotación: 1 de 1 y 47 de 47, y 1 de 1 y 4 de 4. En las otras 15 regiones el Lab deniega las llamadas necesarias y **no verificamos las firmas**; comprobamos hashes y encadenamiento, sin errores.

## Clasificación de actores

| Actor | Regla |
|---|---|
| `pipeline` | `userAgent` contiene `finlogix-pipeline` |
| `cloudformation` | `invokedBy` `cloudformation.amazonaws.com` |
| `plataforma-lab` | Sesiones `vocareum/*`, la cuenta 117530877863 y `LabRole/MainMonitoringFunction` |
| `cognito-publico` | API de Cognito sin credenciales IAM. El origen (operador, Lambda, nodos) lo inferimos por la IP |
| `nodo-sesion-restringida`, `nodo-instance-profile` | Sesiones `LabRole` `finlogix-carga-*` o con ID de instancia |
| `nodo-ssm` | `aws:ec2-instance/i-*` (registro en SSM) |
| `lambda-rotacion` | Sesión de la función. Incluye 3 `kms:Decrypt` de `LabRole/awslambda_*`: su contexto de cifrado nombra `finlogix-rotacion-cognito`, son `dryRun` y coinciden en el segundo con su `CreateFunction` |
| `pruebas-equipo` | `LabRole/prueba-6r3-*`, sobre recursos temporales |
| `autoscaling`, `elb`, `servicio:*` | Resto de eventos con `invokedBy` |
| `operador` | Sesión `voclabs` del Lab |

La columna `identidad` del CSV conserva el rol y la sesión. La plataforma del Lab y el operador comparten la cuenta, pero no la sesión: ningún evento `voclabs` viene de las IP desde las que la plataforma usa sus propios roles. Los dos `GetSigninToken` (acceso a la consola) cuentan como operador aunque vienen de otras IP.

## Línea de tiempo

| Hora | Hito | Actor | Evento que lo respalda |
|---|---|---|---|
| 12 00:29:19 | Primer despliegue de la rotación; falla | pipeline; operador | `ExecuteChangeSet` (`9dd3f3e`); `RotationFailed` 00:29:49; `CancelUpdateStack` 00:30:37 |
| 12 00:37:09 | Reintento correcto | pipeline | `ExecuteChangeSet` (`9f8bf19`) |
| 12 00:44:17 | Rotación del secreto: inicio | operador | `RotateSecret` |
| 12 00:44:18 | Secreto nuevo pendiente | lambda-rotacion | `PutSecretValue` (`AWSPENDING`), `AddUserPoolClientSecret` |
| 12 00:44:19 | Secreto nuevo vigente | lambda-rotacion | `UpdateSecretVersionStage`, `RotationSucceeded` |
| 12 00:49:46 | Borrado del secreto anterior | lambda-rotacion | `DeleteUserPoolClientSecret` |
| 12 01:16:30 | Despliegue | pipeline | `ExecuteChangeSet` (`8022994`) |
| 12 01:34:10 y 01:34:48 | Cambios en `finlogix-base` y `finlogix-auditoria` | operador | `ExecuteChangeSet` |
| 12 01:47:17 y 02:07:05 | Despliegues | pipeline | `ExecuteChangeSet` (`b752438`, `37108cc`) |
| 12 02:43:51 | Cierre de sesión del Lab | plataforma-lab | `StopInstances`; `StartInstances` 02:45:36 |
| 12 03:31:49 y 03:34:52 | Destrucción de `finlogix` (dos intentos) | operador | `DeleteStack`; `DeleteBucket` `BucketNotEmpty` 03:33:59 |
| 12 13:06:47 a 13:07:03 | Recreación de `finlogix` | pipeline; cloudformation | `CreateChangeSet`, `ExecuteChangeSet` (`514599e`), `CreateVpc` |
| 12 13:09:15 | Nodo nuevo lee el secreto | nodo-sesion-restringida | `GetSecretValue` |
| 12 13:53:11 | ASG en 0 y cierre de sesión del Lab | operador; plataforma-lab | `UpdateAutoScalingGroup` a 0 (13:53:11); `StopInstances` |
| 12 16:15:23 | Reanudación | operador | `UpdateAutoScalingGroup` a 2; `RunInstances` 16:15:31 |
| 12 16:21:00 | Prueba 2, corrida 1 | operador | `StopInstances` con `force` |
| 12 16:49:05 | Cambio de target groups | pipeline; cloudformation | `ExecuteChangeSet` (`51af61d`), `ModifyTargetGroupAttributes` 16:49:11 |
| 12 16:55:37 | Prueba 2, corrida 2 | operador | `StopInstances` con `force` |
| 12 17:51:54 a 17:52:42 | Prueba 3: intentos desde un nodo | nodo-instance-profile; nodo-sesion-restringida | `DeleteBucket`, `PutBucketPolicy`, `CreateUser` y otros, denegados |
| 12 17:54:34 a 17:54:40 | Prueba 3: restauración en `pruebas/restauracion/` | operador | `PutObject`, `DeleteObject`, `GetObject` (`NoSuchKey`), `CopyObject` |
| 12 17:54:43 a 17:54:50 | Prueba 3: imposibilidades del Lab | operador | `CreateRole`, `CreateVirtualMFADevice`, `StartInstanceRefresh`, `DescribeVpcs` (sa-east-1), denegados |
| 12 20:11:05 | Cierre de sesión del Lab | plataforma-lab | `StopInstances`; 30 arranques fallidos entre 20:13 y 01:03 |
| 13 01:33:38 | Reanudación | operador | `UpdateAutoScalingGroup` a 2 |
| 13 01:50:41 | Despliegue de HSTS | pipeline; cloudformation | `ExecuteChangeSet` (`43471aa`), `ModifyListenerAttributes` 01:50:46, `PutObject` 01:55:16 |

El `CREATE_COMPLETE` de las 13:09:37 es un estado de CloudFormation y no tiene un evento propio en CloudTrail.

## Trazabilidad de cambios

La recreación y las actualizaciones de `finlogix` figuran como `CreateChangeSet`/`ExecuteChangeSet`. CloudTrail guarda el SHA en la clave del código de la Lambda (`lambda/rotacion-cognito/<sha>.zip`), registrada segundos después de cada ejecución. Los siete despliegues correctos también tienen su `PutObject` en `deployments/<sha>/`.

| `ExecuteChangeSet` | Commit | Run | Resultado | Aprobado | `deployments/<sha>/` |
|---|---|---|---|---|---|
| 12 00:29:19 | `9dd3f3e` | 48904311158 | Falló y se revirtió | Sí | No (falló) |
| 12 00:37:09 | `9f8bf19` | 48906573028 | Correcto | Sí | 00:42:15 |
| 12 01:16:30 | `8022994` | 48910333775 | Correcto | Sí | 01:21:04 |
| 12 01:47:17 | `b752438` | 48914451788 | Correcto | Sí | 01:51:52 |
| 12 02:07:05 | `37108cc` | 48916652325 | Correcto | Sí | 02:11:38 |
| 12 13:06:58 | `514599e` | 48925990940 | Correcto | Sí | 13:10:01 |
| 12 16:49:05 | `51af61d` | 48999228188 | Correcto | Sí | 16:53:39 |
| 13 01:50:41 | `43471aa` | 49052692108 | Correcto | Sí | 01:55:16 |

Todas las aprobaciones son de la misma cuenta que publica los commits (`05_runs_github.txt`); la falta de separación de funciones ya está declarada en la Prueba 3.

**Fuera del pipeline, sin run ni aprobación:** `ExecuteChangeSet` del operador sobre `finlogix-base` (12 00:22:00 y 01:34:10) y `finlogix-auditoria` (12 01:34:48), y los dos `DeleteStack` de `finlogix`. El stack de prueba `prueba-6r3-cfn` se creó y borró a las 00:05 y 00:07.

## Acceso a secretos

`GetSecretValue` en la ventana: 88. Todos los que devolvieron un valor de la aplicación son sobre `finlogix/cognito/app-client-secret`.

| Actor | Con éxito | Con error | ¿Esperado? |
|---|---|---|---|
| `nodo-sesion-restringida` | 33, desde 31 instancias (32 al arrancar y 1 en la Prueba 3) | 2 `AccessDenied` (pruebas de permisos) | Sí |
| `lambda-rotacion` | 18 | 6 `ResourceNotFoundException`: pide `AWSPENDING` antes de crearlo | Sí |
| `cloudformation` | 3 (00:29, 00:30 y 00:37) | 0 | Sí, durante el despliegue |
| `operador` | **24** | 0 | **No** |
| `nodo-instance-profile` | **1** | 1 `ResourceNotFoundException` | **No** (desviación B) |

- **Sesión restringida e instance profile.** El instance profile leyó secretos **solo en la Prueba 3**: el secreto de Cognito a las 17:51:54 y un secreto inexistente a las 17:51:59, que respondió `ResourceNotFoundException` y no `AccessDenied`. No hay otras lecturas suyas en la ventana. Todas las demás lecturas desde los nodos usan la sesión restringida.
- **`ListSecrets`** (nombres, no valores): 3 del operador, 1 del instance profile (Prueba 3, permitido) y 1 de la sesión restringida (denegado).
- **Operador (AC-6).** Las 24 lecturas salen de su IP, entre 00:31 y 02:19 y entre 13:19 y 13:29. El operador declara que las hizo durante las pruebas para calcular el `SECRET_HASH`. En el repositorio, el script que lee el secreto es `scripts/acceso.py`; `scripts/e2e.sh` no lo lee, porque inicia sesión por la API y es el backend quien calcula el hash. 16 lecturas vienen de Boto3 y 8 de la AWS CLI; CloudTrail no registra qué script hizo cada llamada.
- **Recomendación.** Un app client de pruebas separado, con su propio secreto, para que las pruebas no requieran el de la aplicación. El backend acepta un solo `client_id` (`backend/internal/auth/verifier.go`), así que probar la API con ese cliente exige aceptarlo en el entorno de pruebas.
- **Valores en los registros.** En los 14.839 eventos originales, CloudTrail ocultó las 3 apariciones de `clientSecretValue` (`HIDDEN_DUE_TO_SECURITY_REASONS`); no hay `SecretString`, `SecretBinary` ni `secretAccessKey`, y `GetSecretValue` no registra respuesta. Las respuestas de `AssumeRole` sí traen el `sessionToken`, que sin la `secretAccessKey` no permite firmar llamadas; no lo copiamos a ninguna evidencia.

## Errores por actor

| Actor | Errores | `errorCode` (cantidad) |
|---|---|---|
| `cloudformation` | 284 | `AccessDenied` 33, `ResourceNotFoundException` 32, `NoSuchCORSConfiguration` 29, `V1APIsNotAllowed` 29, `ReplicationConfigurationNotFoundError` 29, `MetadataConfigurationNotFound` 29, `NoSuchWebsiteConfiguration` 29, `NoSuchLifecycleConfiguration` 26, `Client.InvalidSubnetID.NotFound` 8, `NoSuchBucketPolicy` 7, `Client.DependencyViolation` 6, `Client.InvalidPermission.NotFound` 4, `WAFNonexistentItemException` 3, `Client.InvalidInternetGatewayID.NotFound` 3, `Client.InvalidSecurityGroupRuleId.NotFound` 2, `ListenerNotFoundException` 2, `Client.InvalidRouteTableID.NotFound` 2, `TargetGroupNotFoundException` 2, `Client.InvalidGroup.NotFound` 2, `Client.InvalidVpcID.NotFound` 2, `RuleNotFoundException` 1, `Client.InvalidLaunchTemplateId.NotFound` 1, `LoadBalancerNotFoundException` 1, `BucketNotEmpty` 1, `Client.RequestLimitExceeded` 1 |
| `operador` | 125 | `ValidationException` 44, `AccessDenied` 32, `LoadBalancerNotFoundException` 20, `ResourceNotFoundException` 14, `LimitExceededException` 3, `UserNotFoundException` 3, `NoSuchEntityException` 3, `InvalidParameterException` 2, `Client.UnauthorizedOperation` 2, `NoSuchLifecycleConfiguration` 1, `NoSuchKey` 1 |
| `cognito-publico` | 49 | `NotAuthorizedException` 47, `CodeMismatchException` 2 |
| `plataforma-lab` | 47 | `Client.UnauthorizedOperation` 30, `AccessDenied` 12, `NoSuchEntityException` 5 |
| `nodo-instance-profile` | 34 | `AccessDenied` 20, `BucketNotEmpty` 5, `MalformedPolicy` 4, `NoSuchBucket` 1, `ValidationException` 1, `InvalidArgument` 1, `NoSuchEntityException` 1, `ResourceNotFoundException` 1 |
| `autoscaling` | 30 | `Client.DryRunOperation` 30 |
| `servicio:aws-internal` | 30 | `AccessDenied` 30 |
| `nodo-sesion-restringida` | 22 | `AccessDenied` 20, `Client.UnauthorizedOperation` 1, `NoSuchBucket` 1 |
| `lambda-rotacion` | 10 | `ResourceNotFoundException` 6, `DryRunOperationException` 3, `InvalidRequestException` 1 |
| `pruebas-equipo` | 7 | `ResourceNotFoundException` 6, `AccessDenied` 1 |
| `servicio:lambda` | 5 | `DryRunOperationException` 5 |
| `elb` | 3 | `Client.InvalidParameterValue` 3 |
| `servicio:cognito-idp` | 1 | `ResourceNotFoundException` 1 |
| `pipeline` | 1 | `ValidationException` 1 |
| **Total** | **648** | |

### `cloudformation` (284)

Son respuestas que reciben sus manejadores al leer o crear recursos; los ocho despliegues correctos, la recreación y la destrucción terminaron.

| Grupo | Errores | Qué son |
|---|---|---|
| Subconfiguración ausente | 180 | Lee opciones de los buckets (CORS, réplica, ciclo de vida, sitio web, metadatos, política) y del WAF que no están definidas |
| Lectura no permitida por el Lab | 33 | `AccessDenied` en `GetBucketObjectLockConfiguration` (29), `GetServiceQuota` (3) y `HeadBucket` (1) |
| Recurso inexistente | 59 | Comprobaciones antes de crear o después de borrar (`*NotFound`) |
| No completadas al primer intento | 12 | `DetachInternetGateway` (6) y `CreateSubnet` (1) tuvieron éxito al reintentar. `DeleteBucket` `BucketNotEmpty` (1) causó el `DELETE_FAILED` y el segundo `DeleteStack`. `RevokeSecurityGroupEgress` (4): no existía la regla que se pedía revocar |

### `nodo-instance-profile` (34)

Ninguno es de la aplicación: todos ocurren en pruebas de permisos que ejecutamos por SSM.

| Prueba | Errores | Detalle |
|---|---|---|
| 6R-3a (00:23–00:24) | 3 | `NoSuchBucket`, `ValidationException` y un `BucketNotEmpty` |
| 6R-3d, línea base (01:32) | 11 | 3 `AccessDenied` en artefactos; 4 `BucketNotEmpty` y 4 `MalformedPolicy` en los demás buckets: la petición **pasó la autorización** |
| 6R-3d, tras el cambio (02:01) | 11 | 11 `AccessDenied` |
| **Prueba 3** (17:51–17:52) | 9 | 6 `AccessDenied` y 3 respuestas que no son denegación (`InvalidArgument`, `NoSuchEntity`, `ResourceNotFound`) |

### Intentos denegados de la Prueba 3 frente al resto

| Actor | Intentos denegados |
|---|---|
| `nodo-instance-profile` (6) | `AttachRolePolicy`, `CreateUser`, `DeleteBucket`, `DeleteObject`, `PutBucketPolicy`, `PutRolePolicy` |
| `nodo-sesion-restringida` (10) | Los anteriores (`DeleteObject` dos veces), `GetSecretValue`, `GetUser` y `ListSecrets` |
| `operador` (4) | `CreateRole`, `CreateVirtualMFADevice`, `StartInstanceRefresh` y `DescribeVpcs` en sa-east-1 |

Son 20 denegaciones. La misma ventana tiene otros 7 errores esperados por el diseño de la prueba. Los 621 errores restantes de la ventana total son ajenos a la Prueba 3; fuera de `cloudformation` y de los nodos, los principales son 49 de `cognito-publico` (credenciales o códigos rechazados), 30 `DryRunOperation` de `autoscaling`, 30 `kms:Decrypt` de los arranques fallidos, 30 `DescribeInstances` denegados a la función del Lab con la sesión cerrada y 117 del operador (sondeos de recursos inexistentes y consultas de la consola).

## Hallazgos

Requerimientos de la Tabla 2 del informe:

| Requerimiento | Texto | Criterio |
|---|---|---|
| RF-05 | Desplegar solo por el pipeline | Todo cambio en producción proviene de un run aprobado y registrado |
| RNF-03 | Mínimo privilegio para los nodos | Las instancias solo leen su secreto y no pueden borrar buckets ni cambiar sus políticas |
| RNF-09 | Auditoría verificable de toda acción administrativa | Eventos de CloudTrail con validación de integridad |

Donde ninguno aplica, citamos el texto del caso.

| ID | Hallazgo | Esperado | Observado | Requerimiento | Control NIST |
|---|---|---|---|---|---|
| H-01 | **Cumple.** Trail activo y completo en gestión | CloudTrail activo, multirregión, con validación y cifrado | Así está configurado; 14.839 eventos en la ventana | RNF-09 | AU-2, AU-12 |
| H-02 | **Cumple, con límite.** Integridad de los registros | Logs íntegros y verificables | Sin archivos inválidos; en 15 regiones solo hashes, sin firma | RNF-09 | AU-9 |
| H-03 | **Cumple.** Despliegues trazables | Cada despliegue asociado a un commit y una aprobación | 8 de 8 con SHA en CloudTrail y run aprobado | RF-05 | CM-3, AU-3 |
| H-04 | **Cumple.** Destrucción y recreación registradas | Atribuibles a una identidad | `DeleteStack` del operador; recreación por `CreateChangeSet`/`ExecuteChangeSet` del pipeline | RNF-09 | AU-2 |
| H-05 | **Cumple.** Rotación registrada de extremo a extremo | Cada paso con actor y hora, sin valores | 7 eventos entre 00:44:17 y 00:49:46; valor oculto | RNF-09 | IA-5, AU-2 |
| H-06 | **Cumple.** Denegaciones registradas | Los intentos no autorizados quedan en el registro | 20 de la Prueba 3, incluido el de sa-east-1 | RNF-09, RNF-03 | AU-2, AC-6 |
| H-07 | **Desviación.** El operador lee el secreto de la aplicación | Solo lo leen los nodos, la Lambda y el despliegue | 24 `GetSecretValue` con la sesión del operador, para calcular el `SECRET_HASH` en las pruebas. Recomendación: app client de pruebas separado | Caso: mínimo privilegio (RNF-03 cubre solo los nodos) | AC-6, AU-6 |
| H-08 | **Desviación.** El instance profile puede leer secretos | Solo la sesión restringida, y solo su secreto | Lo leyó en la Prueba 3 y recibió `ResourceNotFound` al pedir otro. Sin más lecturas. No podemos acotar `LabRole` | RNF-03 | AC-6 |
| H-09 | **Desviación corregida.** Borrado de buckets y cambio de políticas desde los nodos | Denegado en todos los buckets | A las 01:32, `BucketNotEmpty` y `MalformedPolicy` en cuatro buckets; a las 02:01, `AccessDenied` | RNF-03 | AC-6, CM-3 |
| H-10 | **Desviación.** Stacks cambiados a mano | Todo cambio pasa por el pipeline con aprobación | Sin run ni aprobación: 3 `ExecuteChangeSet` en los stacks permanentes y 2 `DeleteStack` de `finlogix` | RF-05 | CM-3 |
| H-11 | **Desviación.** Capacidad del ASG cambiada fuera de CloudFormation | Capacidad definida solo por la plantilla | Procedimiento operativo del entorno, no un despliegue, pero sigue siendo un cambio fuera del pipeline: 5 `UpdateAutoScalingGroup` desde la CLI del operador (6 intentos) | RF-05 | CM-3 |
| H-12 | **Desviación controlada.** Pruebas de falla sobre el secreto y el app client reales | Cambios solo por la Lambda o el despliegue | El operador ejecutó `PutSecretValue`, `UpdateSecretVersionStage` y alta y baja de client secrets entre 00:31 y 01:23 (recuperación del despliegue fallido y pruebas de falla 6R-3) | RF-05 | CM-3, IA-5 |
| H-13 | **Cumple.** Alta de usuarios por administrador | Solo un administrador crea usuarios | 3 `AdminCreateUser` del operador a las 13:12, ningún evento `SignUp` en la ventana | RNF-09 | AC-2 |
| H-14 | **Riesgo residual del entorno.** La plataforma del Lab tiene privilegios administrativos sobre la cuenta | Solo el equipo cambia recursos y permisos | `StopInstances` (3), `StartInstances` (1) y cambios de políticas IAM, incluidas las de `voclabs`; provoca terminaciones del ASG. CloudTrail lo registra y lo atribuye | RNF-09 (registra y atribuye); caso: limitaciones de AWS Academy | AC-2, AC-6, AU-6 |
| H-15 | **Limitación del entorno.** La plataforma detiene las instancias al cerrar la sesión del Lab | Disponibilidad continua | Detenciones a las 02:43 y 20:11. Ver detalle abajo. No es una falla de la arquitectura | Disponibilidad; RNF-05 trata la caída de un nodo, no este caso | CP-10, AU-2 |
| H-16 | **Recomendación no verificada.** Sin eventos de objetos en el bucket de auditoría | Saber quién lee, escribe o borra los registros | No se registran. A las 02:01 un nodo intentó borrar una versión en ese bucket (evidencia 6R-3d) y CloudTrail no tiene el evento | RNF-09 | AU-9 |
| H-17 | **Desviación.** Eventos de datos solo en artefactos | Trazar el borrado de cualquier registro | El vaciado de los buckets de logs y del WAF antes de destruir el stack (6R-4) no dejó eventos por objeto | RNF-09 | AU-12 |
| H-18 | **Desviación.** Sin alertas ni revisión automática | Avisar ante eventos críticos | Las plantillas no definen alarmas, reglas ni filtros sobre CloudTrail, y el trail no envía a CloudWatch Logs ni SNS. La revisión es manual | Caso: revisar eventos críticos y alertas | AU-6 |

### H-10, H-11 y H-12: cambios fuera del pipeline

**Stacks permanentes**, aplicados por el operador con la AWS CLI:

| Fecha (UTC) | Stack | Cambio |
|---|---|---|
| 2026-12-12 00:22:00 | `finlogix-base` | Creación: bucket del código de la Lambda, con versionado, cifrado, ciclo de vida, bloqueo de acceso público y política que exige TLS |
| 2026-12-12 01:34:10 | `finlogix-base` | Política del bucket de código: negación de borrado (6R-3d) |
| 2026-12-12 01:34:48 | `finlogix-auditoria` | Política del bucket de auditoría: negación de borrado (6R-3d) |

Las plantillas están en el repositorio (`infra/base.yaml`, `infra/auditoria.yaml`). Los dos `DeleteStack` de `finlogix` (2026-12-12 03:31:49 y 03:34:52) fueron la destrucción previa a la recreación.

**Capacidad del ASG.** Es un procedimiento operativo del entorno para no consumir créditos del Lab entre sesiones. No son despliegues (no cambian plantilla ni código), pero **siguen siendo cambios fuera del pipeline**, sin run ni aprobación. Mientras está en 0, el ASG difiere de la plantilla (`MinSize` y `DesiredCapacity` en 2).

| Fecha (UTC) | `minSize` / `desiredCapacity` |
|---|---|
| 2026-12-11 23:49:25 | 2 |
| 2026-12-12 02:48:31 | 2 |
| 2026-12-12 13:53:11 | 0 |
| 2026-12-12 16:15:23 | 2 |
| 2026-12-13 01:33:38 | 2 |

Hubo además un intento fallido a las 12:51:04 del 12, con el stack destruido (`ValidationException`).

### H-15: detenciones por cierre de sesión

Las detenciones a cargo de la plataforma son las de las 02:43:51 y las 20:11:05 del 12. A las 13:53 el operador ya había puesto el ASG en 0 (13:53:11); la plataforma emitió su `StopInstances` 15 segundos después y el ASG terminó las instancias a las 13:53:38. En los tres cierres, segundos antes de cada `StopInstances` se asocia la política `voc-cancel-cred` al rol `voclabs`.

| Detención | Qué pasó después |
|---|---|
| 12 02:43:51 | La plataforma reinició las instancias a las 02:45:36 (sesión nueva) y el ASG reemplazó |
| 12 20:11:05 | El ASG, todavía en 2, intentó reemplazar con la sesión cerrada: 30 arranques fallidos entre 20:12 y 01:03. El reemplazo estable llegó tras la reanudación (13 01:33:45) |

**Por qué dejamos el ASG en 0.** El cierre de las 20:11 muestra qué ocurre si no lo hacemos: los 30 arranques fallaron con `kms:Decrypt` denegado sobre el volumen, lo que atribuimos a la sesión cerrada. Con la sesión cerrada el servicio no está disponible en ningún caso.

### H-16: recomendación

Registrar eventos de datos en el bucket de auditoría mediante selectores avanzados que excluyan las escrituras del propio CloudTrail, para no generar un ciclo. **No la verificamos:** probar la exclusión exige cambiar el trail y no lo haremos. La [documentación de selectores avanzados](https://docs.aws.amazon.com/awscloudtrail/latest/APIReference/API_AdvancedFieldSelector.html) permite filtrar por `userIdentity.arn`, `eventName`, `readOnly` y `resources.ARN`, pero no indica con qué identidad registraría CloudTrail sus propias escrituras. Una alternativa es excluir `eventName` `PutObject`: conserva lecturas y borrados, pero deja sin registro las sobrescrituras.

## Límites de este análisis

- La firma de los digests solo se validó en us-east-1 y us-west-2.
- La propia prueba generó llamadas: algunas lecturas de las 02:07–02:08 están dentro de la ventana, como `operador`; las denegadas en otras regiones son posteriores al cierre.
- El origen de `cognito-publico` se infiere por la IP.

## Conteos

### Por actor

| Actor | Eventos | Con error |
|---|---|---|
| `plataforma-lab` | 4231 | 47 |
| `operador` | 2380 | 125 |
| `autoscaling` | 2282 | 30 |
| `cloudformation` | 1957 | 284 |
| `servicio:cloudtrail` | 1137 | 0 |
| `nodo-instance-profile` | 740 | 34 |
| `lambda-rotacion` | 736 | 10 |
| `servicio:ec2` | 284 | 0 |
| `pipeline` | 225 | 1 |
| `servicio:aws-internal` | 192 | 30 |
| `servicio:lambda` | 126 | 5 |
| `cognito-publico` | 100 | 49 |
| `nodo-sesion-restringida` | 90 | 22 |
| `servicio:fas.s3` | 81 | 0 |
| `servicio:ebs` | 63 | 0 |
| `servicio:secretsmanager` | 58 | 0 |
| `pruebas-equipo` | 43 | 7 |
| `servicio:events` | 35 | 0 |
| `elb` | 35 | 3 |
| `nodo-ssm` | 33 | 0 |
| `servicio:wafv2` | 6 | 0 |
| `servicio:acm` | 4 | 0 |
| `servicio:cognito-idp` | 1 | 1 |
| **Total** | **14839** | **648** |

### Por `eventName`

342 combinaciones de `eventSource` y `eventName`, de mayor a menor.

```text
 1698 ec2:DescribeInstances                                     6 iam:GetUser
 1173 elasticloadbalancing:DescribeTargetHealth                 6 kms:DescribeKey
 1096 sagemaker:ListNotebookInstances                           6 logs:DescribeIndexPolicies
 1054 sagemaker:ListTrainingJobs                                6 logs:DescribeResourcePolicies
  971 sts:AssumeRole                                            6 notifications:ListManagedNotificationEvents
  951 kms:GenerateDataKey                                       6 resource-explorer-2:Search
  623 autoscaling:DescribeAutoScalingGroups                     6 s3:ListObjects
  368 cloudformation:DescribeStacks                             6 wafv2:GetWebACLForResource
  357 logs:FilterLogEvents                                      5 acm:DescribeCertificate
  348 ssm:UpdateInstanceInformation                             5 ce:GetCostAndUsage
  346 kms:Decrypt                                               5 ec2:CreateSubnet
  342 ec2:DescribeInstanceStatus                                5 ec2:GetConsoleOutput
  320 secretsmanager:DescribeSecret                             5 ec2:StopInstances
  218 autoscaling:DescribeScalingActivities                     5 elasticloadbalancing:DescribeRules
  208 s3:GetBucketAcl                                           5 iam:DeleteRolePolicy
  196 ec2:DescribeLaunchTemplateVersions                        5 iam:ListPolicies
  157 ssm:ListInstanceAssociations                              5 iam:UpdateRole
  129 kms:CreateGrant                                           5 lambda:AddPermission20150331v2
  127 kms:RetireGrant                                           5 lambda:UpdateFunctionCode20150331v2
   99 elasticloadbalancing:DescribeTargetGroups                 5 route53:ListHostedZones
   93 ec2:RunInstances                                          5 s3:CreateBucket
   88 secretsmanager:GetSecretValue                             5 secretsmanager:ListSecrets
   86 ec2:DescribeTags                                          4 account:GetAccountInformation
   80 secretsmanager:TagResource                                4 cloudtrail:ListPublicKeys
   77 elasticloadbalancing:DescribeTargetGroupAttributes        4 cognito-idp:CreateUserPool
   68 lambda:GetFunction20150331v2                              4 cognito-idp:CreateUserPoolClient
   67 ec2:DescribeSubnets                                       4 cognito-idp:DeleteUserPool
   66 ec2:DeleteNetworkInterface                                4 ec2:AssociateRouteTable
   64 elasticloadbalancing:RegisterTargets                      4 ec2:AuthorizeSecurityGroupIngress
   63 ec2:SharedSnapshotVolumeCreated                           4 ec2:DeleteSubnet
   63 kms:GenerateDataKeyWithoutPlaintext                       4 ec2:DescribeRegions
   60 elasticloadbalancing:DeregisterTargets                    4 ec2:DisassociateRouteTable
   58 cognito-idp:InitiateAuth                                  4 elasticloadbalancing:ModifyTargetGroupAttributes
   56 cloudformation:DescribeChangeSet                          4 iam:CreatePolicyVersion
   51 elasticloadbalancing:DescribeLoadBalancers                4 iam:DeletePolicyVersion
   49 ec2:DescribeVpcs                                          4 iam:GetPolicy
   47 cloudformation:DescribeStackEvents                        4 iam:ListPolicyVersions
   47 s3:DeleteObject                                           4 lambda:GetAccountSettings20160819
   45 sts:GetCallerIdentity                                     4 notifications:ListNotificationHubs
   44 cognito-idp:ListUserPoolClientSecrets                     4 s3:GetBucketLocation
   44 s3:GetObject                                              4 s3:PutBucketEncryption
   42 rekognition:DescribeProjects                              4 s3:PutBucketPublicAccessBlock
   42 sagemaker:ListApps                                        4 s3:PutBucketVersioning
   41 ssm:GetCommandInvocation                                  4 secretsmanager:GetRandomPassword
   37 ec2:DescribeRouteTables                                   4 uxc:GetAccountColor
   35 autoscaling:UpdateAutoScalingGroup                        3 autoscaling:StartInstanceRefresh
   33 ssm:RegisterManagedInstance                               3 cloudformation:DeleteStack
   32 ec2:DescribeLaunchTemplates                               3 cloudformation:ListStacks
   31 autoscaling:DescribeAutoScalingInstances                  3 cognito-idp:AdminAddUserToGroup
   31 cloudformation:SignalResource                             3 cognito-idp:AdminCreateUser
   31 ec2:CreateTags                                            3 cognito-idp:AssociateSoftwareToken
   31 ec2:DescribeAvailabilityZones                             3 cognito-idp:CreateGroup
   31 ec2:DescribeInstanceAttribute                             3 cognito-idp:DeleteGroup
   31 ec2:TerminateInstances                                    3 cognito-idp:DescribeUserPool
   31 s3:GetBucketVersioning                                    3 cognito-idp:ListUserPools
   30 glue:GetJobs                                              3 cognito-idp:VerifySoftwareToken
   30 redshift:DescribeClusters                                 3 ec2:AuthorizeSecurityGroupEgress
   30 s3:GetBucketEncryption                                    3 iam:CreateUser
   30 s3:GetBucketLifecycle                                     3 iam:ListRoles
   30 s3:GetBucketPublicAccessBlock                             3 kms:Encrypt
   30 s3:PutObject                                              3 lambda:RemovePermission20150331v2
   29 s3:GetAccelerateConfiguration                             3 logs:PutRetentionPolicy
   29 s3:GetBucketAbac                                          3 monitoring:DescribeAlarms
   29 s3:GetBucketAnalyticsConfiguration                        3 s3:DeleteBucketPolicy
   29 s3:GetBucketCors                                          3 s3:ListBuckets
   29 s3:GetBucketDefaultStorageClass                           3 secretsmanager:CancelRotateSecret
   29 s3:GetBucketIntelligentTieringConfiguration               3 secretsmanager:CreateSecret
   29 s3:GetBucketInventoryConfiguration                        3 secretsmanager:DeleteSecret
   29 s3:GetBucketLogging                                       3 secretsmanager:EndSecretVersionDelete
   29 s3:GetBucketMetadataConfiguration                         3 secretsmanager:StartSecretVersionDelete
   29 s3:GetBucketMetadataTableConfiguration                    3 secretsmanager:UpdateSecret
   29 s3:GetBucketMetricsConfiguration                          3 servicequotas:GetServiceQuota
   29 s3:GetBucketNotification                                  3 ssm:DescribeInstanceInformation
   29 s3:GetBucketObjectLockConfiguration                       3 wafv2:GetLoggingConfiguration
   29 s3:GetBucketOwnershipControls                             2 autoscaling:CreateAutoScalingGroup
   29 s3:GetBucketReplication                                   2 autoscaling:DeleteAutoScalingGroup
   29 s3:GetBucketWebsite                                       2 autoscaling:DescribeInstanceRefreshes
   29 s3:ListTagsForResource                                    2 ce:GetCostForecast
   28 elasticloadbalancing:DescribeTags                         2 cloudformation:DescribeType
   26 ec2:DescribeInternetGateways                              2 cloudformation:GetTemplate
   26 iam:GetRole                                               2 cognito-idp:GetUserPoolMfaConfig
   24 glue:ListColumnStatisticsTaskRuns                         2 cognito-idp:GlobalSignOut
   24 glue:ListCrawlers                                         2 cognito-idp:ListUsers
   23 s3:GetBucketPolicy                                        2 cost-optimization-hub:ListEnrollmentStatuses
   22 cloudformation:CreateChangeSet                            2 ec2:AllocateAddress
   22 cloudformation:GetTemplateSummary                         2 ec2:AssociateAddress
   22 ec2:DescribeSecurityGroups                                2 ec2:CreateLaunchTemplate
   21 s3:DeleteBucket                                           2 ec2:CreateNetworkInterface
   20 logs:CreateLogStream                                      2 ec2:CreateSecurityGroup
   20 s3:PutBucketPolicy                                        2 ec2:DeleteLaunchTemplate
   19 autoscaling:SetDesiredCapacity                            2 ec2:DeleteSecurityGroup
   19 autoscaling:TerminateInstanceInAutoScalingGroup           2 ec2:DescribeAccountAttributes
   18 autoscaling:DescribeLifecycleHooks                        2 ec2:GetSecurityGroupsForVpc
   18 autoscaling:DescribeNotificationConfigurations            2 ec2:ModifySubnetAttribute
   18 cognito-idp:GetUser                                       2 ec2:ModifyVpcAttribute
   18 logs:DescribeLogGroups                                    2 ec2:NetworkInterfaceAttachmentCompleted
   18 wafv2:GetWebACL                                           2 elasticloadbalancing:CreateListener
   17 ec2:DescribeKeyPairs                                      2 elasticloadbalancing:CreateTargetGroup
   16 cognito-idp:RespondToAuthChallenge                        2 elasticloadbalancing:DeleteListener
   16 elasticloadbalancing:DescribeListeners                    2 elasticloadbalancing:DeleteTargetGroup
   16 wafv2:ListTagsForResource                                 2 elasticloadbalancing:ModifyTargetGroup
   15 cognito-idp:AddUserPoolClientSecret                       2 kms:GetKeyPolicy
   15 cognito-idp:GetGroup                                      2 kms:GetKeyRotationStatus
   14 cloudformation:DescribeStackResources                     2 kms:ListResourceTags
   14 cloudtrail:DescribeTrails                                 2 resource-explorer-2:ListIndexes
   14 lambda:GetFunctionCodeSigningConfig                       2 s3:PutBucketLogging
   14 lambda:GetFunctionRecursionConfig                         2 signin:ConsoleLogin
   14 lambda:GetRuntimeManagementConfig                         2 signin:GetSigninToken
   14 s3:ListObjectVersions                                     1 acm:ListCertificates
   13 ec2:DescribeNetworkAcls                                   1 cloudformation:CancelUpdateStack
   13 ssm:SendCommand                                           1 cloudformation:CreateStack
   12 bedrock:ListEvaluationJobs                                1 cloudformation:ListStackResources
   12 bedrock:ListModelInvocationJobs                           1 cloudtrail:GetTrail
   12 cognito-idp:DeleteUserPoolClientSecret                    1 cognito-idp:DeleteUserPoolClient
   12 comprehend:ListDocumentClassifiers                        1 cognito-idp:SetUserPoolMfaConfig
   12 comprehend:ListDominantLanguageDetectionJobs              1 cognito-idp:UpdateUserPoolClient
   12 comprehend:ListEntitiesDetectionJobs                      1 ec2:AttachInternetGateway
   12 comprehend:ListEntityRecognizers                          1 ec2:AutomatedDefaultVpcCreation
   12 comprehend:ListEventsDetectionJobs                        1 ec2:CreateDefaultVpcResourceCreation
   12 comprehend:ListKeyPhrasesDetectionJobs                    1 ec2:CreateInternetGateway
   12 comprehend:ListPiiEntitiesDetectionJobs                   1 ec2:CreateRoute
   12 comprehend:ListSentimentDetectionJobs                     1 ec2:CreateRouteTable
   12 comprehend:ListTargetedSentimentDetectionJobs             1 ec2:CreateVpc
   12 comprehend:ListTopicsDetectionJobs                        1 ec2:CreateVpcResourceCreation
   12 glue:ListSessions                                         1 ec2:DeleteInternetGateway
   12 glue:ListTriggers                                         1 ec2:DeleteRoute
   12 glue:ListWorkflows                                        1 ec2:DeleteRouteTable
   12 rekognition:ListStreamProcessors                          1 ec2:DeleteTags
   12 secretsmanager:UntagResource                              1 ec2:DeleteVpc
   12 ssm:GetParameters                                         1 ec2:DeleteVpcResourceDeletion
   11 cloudformation:ExecuteChangeSet                           1 ec2:DescribeAddresses
   11 secretsmanager:PutSecretValue                             1 ec2:DescribeCapacityReservations
   10 elasticloadbalancing:DescribeLoadBalancerAttributes       1 ec2:DescribeHosts
   10 events:ListRules                                          1 ec2:DescribePlacementGroups
   10 iam:GetPolicyVersion                                      1 ec2:DescribeSnapshots
   10 s3:HeadBucket                                             1 ec2:DescribeVolumeStatus
   10 secretsmanager:UpdateSecretVersionStage                   1 ec2:DescribeVolumes
    9 elasticloadbalancing:DescribeCapacityReservation          1 ec2:StartInstances
    9 iam:ListAttachedRolePolicies                              1 elasticloadbalancing:CreateLoadBalancer
    9 iam:ListRolePolicies                                      1 elasticloadbalancing:CreateRule
    9 logs:CreateLogGroup                                       1 elasticloadbalancing:DeleteLoadBalancer
    8 autoscaling:ResumeProcesses                               1 elasticloadbalancing:DeleteRule
    8 autoscaling:SuspendProcesses                              1 elasticloadbalancing:DescribeSSLPolicies
    8 bedrock:ListModelCustomizationJobs                        1 elasticloadbalancing:ModifyListenerAttributes
    8 ec2:CreateLaunchTemplateVersion                           1 elasticloadbalancing:ModifyLoadBalancerAttributes
    8 ec2:DescribeImages                                        1 health:DescribeEvents
    8 ec2:DescribeVpcAttribute                                  1 iam:CreateRole
    8 ec2:RevokeSecurityGroupEgress                             1 iam:CreateVirtualMFADevice
    8 lambda:CreateFunction20150331                             1 iam:ListUsers
    8 secretsmanager:RotateSecret                               1 iam:SimulatePrincipalPolicy
    8 secretsmanager:RotationStarted                            1 kms:ReEncrypt
    7 autoscaling:DescribeScheduledActions                      1 lambda:ListFunctions20150331
    7 cloudformation:ListChangeSets                             1 lambda:TagResource20170331v2
    7 cloudtrail:GetTrailStatus                                 1 logs:DescribeLogStreams
    7 cloudtrail:LookupEvents                                   1 logs:TagResource
    7 cognito-idp:DescribeUserPoolClient                        1 s3:CopyObject
    7 ec2:DetachInternetGateway                                 1 s3:DeleteObjects
    7 elasticloadbalancing:DescribeListenerAttributes           1 s3:HeadObject
    7 freetier:GetAccountPlanState                              1 s3:PutBucketLifecycle
    7 iam:AttachRolePolicy                                      1 secretsmanager:RotationAbandoned
    7 iam:PutRolePolicy                                         1 secretsmanager:RotationFailed
    7 lambda:DeleteFunction20150331                             1 ssm:DeleteParameter
    7 lambda:GetPolicy20150331v2                                1 ssm:GetParameter
    7 logs:DeleteLogGroup                                       1 ssm:ListTagsForResource
    7 logs:ListTagsForResource                                  1 ssm:PutParameter
    7 secretsmanager:RotationSucceeded                          1 wafv2:AssociateWebACL
    6 cloudformation:DeleteChangeSet                            1 wafv2:CreateWebACL
    6 cognito-idp:AdminGetUser                                  1 wafv2:DeleteLoggingConfiguration
    6 ec2:DescribeSecurityGroupRules                            1 wafv2:DeleteWebACL
    6 elasticloadbalancing:GetLoadBalancerWebACL                1 wafv2:DisassociateWebACL
    6 health:DescribeEventAggregates                            1 wafv2:PutLoggingConfiguration
```
