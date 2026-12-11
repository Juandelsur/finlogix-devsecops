# Iteracion 6R-2: AWS WAF delante del ALB

Despliegue: run 48701320597 (push a main), stack finlogix en UPDATE_COMPLETE; Web ACL `finlogix-waf` (1139 WCU de 1500) asociado al ALB; logging hacia `aws-waf-logs-finlogix-693764518517`. Pruebas contra https://finlogix-alb-1876451750.us-east-1.elb.amazonaws.com (curl -k).

| Prueba | Solicitud | Resultado esperado | Resultado obtenido | Regla del WAF (terminatingRuleId / dentro del grupo) | Hora UTC |
|---|---|---|---|---|---|
| Legitima: portal | GET / | 200 del frontend | 200 (server: nginx) | ninguna (Allow) | 2026-12-11T02:59:54Z |
| Legitima: salud | GET /health | 200 del backend | 200 `{"status":"ok"}` | ninguna (Allow) | 2026-12-11T02:59:55Z |
| Legitima: ruta protegida sin token | GET /api/v1/liquidaciones | 401 del backend, no del WAF | 401 `{"error":"token de acceso ausente o inválido"}` | ninguna (Allow) | 2026-12-11T02:59:56Z |
| XSS | GET /?q=\<script>alert(1)\</script> | 403 del WAF | 403 (server: awselb/2.0) | AWSManagedRulesCommonRuleSet / CrossSiteScripting_QUERYARGUMENTS, BLOCK | 2026-12-11T02:59:56Z (log: 02:59:57Z) |
| Inyeccion SQL | GET /api/v1/liquidaciones?titular=' OR '1'='1 | 403 del WAF | 403 (server: awselb/2.0) | AWSManagedRulesSQLiRuleSet / SQLi_QUERYARGUMENTS, BLOCK | 2026-12-11T02:59:57Z |
| Fuerza bruta, intentos 1 a 22 | 22 POST /api/v1/auth/login, credenciales invalidas, uno por segundo | 401 del backend | 401 en los 22 | ninguna (Allow) | 2026-12-11T03:00:02Z a 03:00:39Z |
| Fuerza bruta, intentos 23 a 30 | 8 POST posteriores | 429 del WAF | 429 `{"error":"demasiados_intentos"}` en los 8 | LimiteIntentosLogin, BLOCK (respuesta personalizada 429) | 2026-12-11T03:00:41Z a 03:00:52Z |

## Observaciones

- El bloqueo por frecuencia comenzo en el intento 23 (03:00:41Z), no en el 11. AWS WAF evalua las reglas de frecuencia de forma aproximada y aplica el bloqueo con un retraso de hasta decenas de segundos; el umbral configurado es de 10 solicitudes por 60 s y, una vez activo, el bloqueo se mantuvo en todos los intentos restantes.
- Los 403 del WAF vienen de `awselb/2.0` con cuerpo HTML; los 401 vienen del backend con cuerpo JSON. Asi se distingue el origen de cada respuesta.
- Los logs completos de S3 registran 10 BLOCK (XSS, SQLi y 8 de frecuencia) y 29 ALLOW, consistentes con las solicitudes de muestra del Web ACL.
- El ocultamiento de `authorization` y `cookie` se comprobo con una solicitud bloqueada que los llevaba: ambos valores figuran como REDACTED en el log de S3 (10_ocultamiento_headers.txt).
- Nota: los logs de las demas pruebas no incluian esos headers.
- La IP publica del cliente se omitio de las evidencias.

## Archivos

- 00_verificacion_lab.txt: wafv2 y logging a S3 permitidos en el Lab (recursos de prueba eliminados).
- 01_cfn-lint.txt, 02_checkov_completo.txt, 03_checkov_checks_waf.txt, 04_wcu.txt: validaciones de la plantilla (cfn-lint sin hallazgos; Checkov 0 fallos; 1139 WCU).
- 05_despliegue.txt, 06_pruebas_trafico.txt, 07_fuerza_bruta.txt: despliegue y pruebas.
- 08_muestras_waf.txt, 09_logs_waf_s3.txt: regla terminante de cada bloqueo (solicitudes de muestra y logs de S3).
- 10_ocultamiento_headers.txt: registro literal con authorization y cookie en REDACTED.
