# Prueba 3: control de acceso y segmentación

Fecha: 12 de diciembre de 2026; la repetición de la parte D y la actualización de G son del 13. Horas en UTC. Las pruebas no modificaron la infraestructura. Después, para cerrar la desviación de HSTS, cambiamos la plantilla (commit `43471aa`, run `49052692108`) y repetimos la parte D. Ese despliegue reemplazó las instancias usadas en las partes A, B y C. Las salidas son literales, salvo tres datos que ocultamos: las IPv4 públicas, el nombre de sesión del Lab (`<usuario-lab>`) y el valor de `Master-Key` de la sesión TLS 1.2 en `04_tls.txt` y `04b_tls_hsts.txt`. El ID de la cuenta se mantiene.

## Verificaciones

| Parte | Control NIST | Debe funcionar | Debe fallar | Resultado | Archivo |
|---|---|---|---|---|---|
| A | SC-7 | | 8080, 8081, 22, 80 y 443 directos a cada nodo | Cumple: 10 de 10 `nc` en timeout | `01_acceso_directo.txt` |
| A | SC-7 | | `curl` directo a `:8080/` y `:8081/health` | Cumple: 4 de 4 en timeout | `01_acceso_directo.txt` |
| A | SC-7 | `/health` por el DNS del ALB | | Cumple: 200 | `01_acceso_directo.txt` |
| A | SC-7 | SG de aplicación: 8080 y 8081 solo desde el SG del ALB | Ingreso desde Internet a los nodos | Cumple | `01_acceso_directo.txt` |
| B | AC-6 | Leer el secreto de Cognito (ambas identidades) | | Cumple | `02_minimo_privilegio.txt` |
| B | AC-6 | | `DeleteBucket`, `DeleteObjectVersion`, `PutBucketPolicy` en artefactos (ambas identidades) | Cumple: `AccessDenied` | `02_minimo_privilegio.txt` |
| B | AC-6 | | `CreateUser`, `AttachRolePolicy`, `PutRolePolicy` (ambas identidades) | Cumple: `AccessDenied` | `02_minimo_privilegio.txt` |
| B | AC-6 | | `ListSecrets` y leer otro secreto, sesión restringida | Cumple: `AccessDenied` | `02_minimo_privilegio.txt` |
| B | AC-6 | | `ListSecrets`, instance profile | **No cumple:** permitido | `02_minimo_privilegio.txt` |
| B | AC-6 | | Leer otro secreto, instance profile | **No cumple:** `ResourceNotFoundException`, no `AccessDenied` | `02_minimo_privilegio.txt` |
| C | SC-7 / AC-6 | Token IMDSv2 e `instance-id` desde el host | | Cumple: 200 | `03_imds.txt` |
| C | SC-7 / AC-6 | | `instance-id` sin token | Cumple: 401 | `03_imds.txt` |
| C | SC-7 / AC-6 | Mismo contenedor en la red del host (control) | PUT del token desde un contenedor en bridge | Cumple: timeout en bridge, 200 en host | `03_imds.txt` |
| C | SC-7 / AC-6 | `HttpTokens required`, hop limit 1 en la versión 2 de la plantilla, en uso | | Cumple | `03_imds.txt` |
| D | SC-8(1) | TLS 1.2 (`ECDHE-RSA-AES128-GCM-SHA256`) y TLS 1.3 (`TLS_AES_128_GCM_SHA256`) | TLS 1.1 | Cumple: 1.1 rechazado con alerta `protocol_version` del servidor | `04_tls.txt` |
| D | SC-8(1) | HTTP responde 301 a HTTPS | Contenido por HTTP | Cumple | `04_tls.txt` |
| D | SC-8(1) | HSTS en la respuesta HTTPS de `/` | | Cumple: `max-age=86400` | `04_tls.txt` |
| D | SC-8(1) | HSTS en `/health` y `/api/v1/liquidaciones` (antes del cambio) | | No cumplía: la cabecera no estaba | `04_tls.txt` |
| D | SC-8(1) | HSTS en `/`, `/health` y `/api/v1/liquidaciones` (401) tras el cambio en el ALB | | Cumple: `max-age=86400` en las tres | `04b_tls_hsts.txt` |
| D | SC-8(1) | TLS 1.2 y 1.3 tras el despliegue | TLS 1.1 | Cumple: mismos resultados | `04b_tls_hsts.txt` |
| E | CP-9 | Versionado activo en el bucket de artefactos | | Cumple: `Enabled` | `05_restauracion.txt` |
| E | CP-10 | | Leer el objeto tras borrarlo | Cumple: `NoSuchKey`, queda un delete marker | `05_restauracion.txt` |
| E | CP-9 / CP-10 | Restaurar la versión original por su `VersionId` | | Cumple: RPO cero para el objeto versionado; restauración verificada por sha256 | `05_restauracion.txt` |
| F | AC-6 | | `iam create-role` | Bloqueado: `AccessDenied` (ninguna política lo permite) | `06_imposibilidades.txt` |
| F | IA-2(1) | | `iam create-virtual-mfa-device` | Bloqueado: `AccessDenied` (ninguna política lo permite) | `06_imposibilidades.txt` |
| F | CM-3 | | `autoscaling start-instance-refresh` | Bloqueado: denegación explícita en una SCP; no se inició ningún refresh | `06_imposibilidades.txt` |
| F | CP-7 | | `ec2 describe-vpcs --region sa-east-1` | Bloqueado: `UnauthorizedOperation` (ninguna política lo permite) | `06_imposibilidades.txt` |
| G | IA-2(1) | 2FA de la cuenta de GitHub del operador | | **No verificado:** la API devolvió `null` | `07_operadores.txt` |
| G | CM-3 | El environment `produccion` exige un revisor, sin bypass de administrador y solo desde `main` | Despliegue sin aprobación | Bypass cerrado (`can_admins_bypass: false`); separación de funciones pendiente. No intentamos un despliegue sin aprobar | `07_operadores.txt` |
| H | IA-2(2) | MFA `ON` con TOTP | | Cumple (configuración) | `08_cognito_secrets.txt` |
| H | IA-5 | Política de contraseñas: 10 caracteres, cuatro clases, historial 5, temporal 3 días | | Cumple (configuración) | `08_cognito_secrets.txt` |
| H | IA-5 | Rotación activa cada 30 días, con `AWSCURRENT` y `AWSPREVIOUS` | | Cumple; última rotación 13:07:29 | `08_cognito_secrets.txt` |
| H | AC-2 | Alta de usuarios solo por administrador | Autorregistro | Cumple (configuración). No intentamos un autorregistro | `08_cognito_secrets.txt` |

Los controles de las filas F los asignamos nosotros; el enunciado de la prueba no los fija.

## Controles compensatorios de la parte F

| Imposibilidad | Control compensatorio | Lo que no cubre |
|---|---|---|
| Crear roles IAM | Usamos `LabRole` mediante `LabInstanceProfile`. Lo acotamos con una política de sesión para leer el secreto y con una denegación explícita en las políticas de bucket para las acciones destructivas de S3 | El instance profile conserva los permisos amplios de `LabRole` (desviación 1) |
| Crear dispositivos MFA de IAM | Usuarios de la plataforma: MFA TOTP obligatorio en Cognito (parte H). Operadores: no usamos usuarios IAM, sino credenciales temporales del Lab, y el despliegue exige aprobación en GitHub (parte G) | MFA del operador en AWS: **no declarado**, porque el acceso al Lab pasa por AWS Academy, fuera de nuestra administración. El 2FA de GitHub no quedó verificado |
| Instance refresh del ASG | `UpdatePolicy` `AutoScalingRollingUpdate` de CloudFormation (`MaxBatchSize 1`, `MinInstancesInService 2`, con señales). La Lambda de rotación reemplaza las instancias de forma gradual | Los reemplazos dependen de estos dos mecanismos; ver la limitación de zonas en `../6r3d/` |
| Usar otra región | Dos zonas de disponibilidad, versionado en S3 (parte E) y recreación con CloudFormation (RTO medido de 10 min 49 s, `../6r4/`) | No hay recuperación ante la caída de `us-east-1` |

## Desviaciones y reservas

1. **El mínimo privilegio de Secrets Manager no limita al nodo (AC-6).** La sesión restringida solo lee el secreto de Cognito, pero se obtiene a partir del instance profile (`LabRole`), que sigue disponible en el host. Con él, `ListSecrets` funciona y leer un secreto inexistente no da `AccessDenied`, de donde inferimos que IAM autoriza leer otros secretos. Hoy la cuenta tiene un solo secreto. No podemos crear ni modificar roles en el Lab. Mitigaciones presentes: los contenedores en bridge no alcanzan IMDS (parte C) y los nodos no aceptan conexiones directas (parte A). Ninguna protege ante un compromiso del host.
2. **Las denegaciones de S3 al instance profile vienen de la política del bucket, no del rol.** Aquí solo probamos el bucket de artefactos; los otros cuatro se probaron en `../6r3d/`.
3. **Borrado de versión:** el primer intento usó un `version-id` mal formado y con el instance profile respondió `InvalidArgument`, sin valor como evidencia. Lo repetimos con `version-id null`: `AccessDenied` en ambas identidades.
4. **HSTS: desviación cerrada; se mantiene la limitación del certificado.** El backend no enviaba la cabecera. La declaramos en el listener HTTPS del ALB (`routing.http.response.strict_transport_security.header_value`), con el mismo valor que nginx, y ahora está en las tres rutas probadas, incluida la respuesta 401. Con certificado autofirmado los navegadores ignoran HSTS (RFC 6797, sección 8.1), así que su efecto real no se puede demostrar en este entorno.
5. **CM-3: bypass cerrado; separación de funciones pendiente (riesgo residual).** Desactivamos desde la web el bypass de administradores (`can_admins_bypass: false`; antes `true`) y los despliegues siguen limitados a `main`. El único revisor es `Juandelsur`, con `prevent_self_review: false`: la misma persona puede lanzar y aprobar un despliegue y, como dueña del repositorio, cambiar la regla.
6. **2FA de GitHub sin evidencia.** Se puede completar repitiendo la consulta con un token con scope `user`, o con una captura de la configuración de la cuenta.
7. **Resultado de la parte E: RPO igual a cero para objetos versionados y un procedimiento de restauración verificado por sha256.** La versión anterior a la sobrescritura y al borrado se recuperó íntegra. Los 5,1 s registrados en `05_restauracion.txt` **no son un RTO**: corresponden a una secuencia automatizada sobre un objeto de 94 bytes, con el `VersionId` ya anotado, sin detección de la pérdida ni búsqueda de la versión. El RPO cero no cubre la eliminación de la propia versión ni la caída de la región.
8. **Objetos de prueba:** quedan en `pruebas/restauracion/` tres versiones y un delete marker.
