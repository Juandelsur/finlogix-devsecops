# Opciones de mitigación para la desviación del RNF-05

Estado: **aprobada**; el cambio de la plantilla se aplica en el commit siguiente al de estas evidencias y se probó en la corrida 2 (ver `comparacion.md`). Documentación de AWS consultada el 12 de diciembre de 2026.

Referencias:

- [1] https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-target-groups.html
- [2] https://docs.aws.amazon.com/elasticloadbalancing/latest/application/edit-target-group-attributes.html
- [3] https://docs.aws.amazon.com/elasticloadbalancing/latest/application/target-group-health-checks.html
- [4] https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-troubleshooting.html

## Comparación

| Criterio | a) `weighted_random` + `anomaly_mitigation=on` (ATW) | b) `least_outstanding_requests` |
|---|---|---|
| Atributos | `load_balancing.algorithm.type=weighted_random` y `load_balancing.algorithm.anomaly_mitigation=on` [1][2] | `load_balancing.algorithm.type=least_outstanding_requests` [1][2] |
| Mínimo de targets | La detección de anomalías exige **al menos tres targets healthy**: "Anomaly detection requires a minimum of three healthy targets in the target group" [1] | No encontramos un mínimo documentado |
| Slow start | Incompatible [1][2] | Incompatible [1][2] |
| Sticky sessions | Incompatible [1][2] | No encontramos esa restricción |
| Errores de conexión | Sí: vigila los HTTP 5xx de los targets y las fallas de conexión hacia ellos [1]. Ajusta el tráfico cada 5 s [1] | No los detecta: elige el target con menos solicitudes en curso [2] |

No usamos slow start ni sticky sessions, así que esas incompatibilidades no nos afectan.

## Recomendación: b), más health check cada 5 s

**a) queda descartada.** Cada target group tiene 2 targets (`DesiredCapacity: 2`), y durante la falla queda 1. Sin tres targets healthy no hay detección de anomalías, por lo que ATW no actuaría. Adoptarla obligaría a subir la capacidad a 3 instancias, un cambio de costo y arquitectura que no proponemos aquí.

**b) es aplicable**, y lo que esperamos de ella es una inferencia: la documentación leída no describe su comportamiento ante un target que falla.

| Fase de la corrida 1 | Fallas | Efecto esperado |
|---|---|---|
| Nodo sin responder (504 y sin respuesta) | 36 | `least_outstanding_requests` debería reducirlas: cada intento queda 10 s en curso en el nodo caído y el sano pasa a tener menos |
| Nodo que rechaza la conexión (502) | 14 | El algoritmo **no ayuda y podría empeorarlas**: un rechazo inmediato no acumula solicitudes en curso. El health check de 5 s podría acortar la fase |

**Health check** (intervalo 5 s, timeout 4 s, umbral 2): los rangos admitidos son 5 a 300 s para el intervalo, 2 a 120 s para el timeout y 2 a 10 para el umbral [3]. Fijamos el timeout por debajo del intervalo; las páginas leídas no indican que sea obligatorio. Se espera descartar un nodo en unos 10 s en lugar de 20 s. En la corrida 1 el cambio de estado de EC2 se adelantó al chequeo, y el ALB siguió enviando tráfico entre 8,6 y 16 s después; no sabemos cuánto tarda en dejar de enviarlo tras un `unhealthy`.

**Riesgo:** el ASG usa `HealthCheckType: ELB`, por lo que, pasado el periodo de gracia, reemplazaría un nodo que falle el chequeo durante unos 10 s (antes, 20 s). La rotación del secreto solo consulta el estado `healthy` de los targets y no depende del intervalo.

**El RNF-05 seguiría sin garantizarse.** Las solicitudes ya enviadas a un nodo que cae pueden fallar, y no encontramos en [4] que el ALB las reintente en otro target (en la corrida 1 no lo hizo).

## Cambio propuesto en `infra/template.yaml`

```diff
--- a/infra/template.yaml	2026-12-12 13:36:58
+++ b/infra/template.yaml	2026-12-12 13:36:58
@@ -646,16 +646,19 @@
       TargetType: instance
       HealthCheckProtocol: HTTP
       HealthCheckPath: /
-      # Intervalo de 10s y umbral de 2 detectan un nodo caido en ~20s;
+      # Intervalo de 5s y umbral de 2 para descartar un nodo caido en ~10s;
       # deregistration_delay bajo evita retener conexiones durante el
-      # failover hacia el nodo sano de la otra AZ.
-      HealthCheckIntervalSeconds: 10
-      HealthCheckTimeoutSeconds: 5
+      # failover, y con least_outstanding_requests enviamos menos solicitudes
+      # al nodo que las acumula sin responder.
+      HealthCheckIntervalSeconds: 5
+      HealthCheckTimeoutSeconds: 4
       HealthyThresholdCount: 2
       UnhealthyThresholdCount: 2
       TargetGroupAttributes:
         - Key: deregistration_delay.timeout_seconds
           Value: "15"
+        - Key: load_balancing.algorithm.type
+          Value: least_outstanding_requests
       Tags:
         - Key: Name
           Value: finlogix-tg-frontend
@@ -670,13 +673,15 @@
       TargetType: instance
       HealthCheckProtocol: HTTP
       HealthCheckPath: /health
-      HealthCheckIntervalSeconds: 10
-      HealthCheckTimeoutSeconds: 5
+      HealthCheckIntervalSeconds: 5
+      HealthCheckTimeoutSeconds: 4
       HealthyThresholdCount: 2
       UnhealthyThresholdCount: 2
       TargetGroupAttributes:
         - Key: deregistration_delay.timeout_seconds
           Value: "15"
+        - Key: load_balancing.algorithm.type
+          Value: least_outstanding_requests
       Tags:
         - Key: Name
           Value: finlogix-tg-backend
```

`git apply --check` acepta el diff. No ejecutamos cfn-lint ni Checkov sobre él (no están instalados en el equipo); Checkov corre como gate en el pipeline.

## Drenaje en el apagado (propuesta, no implementada)

En las dos corridas los 14 errores 502 ocurrieron porque los contenedores se detuvieron unos segundos antes que la máquina, mientras el ALB seguía enviándole solicitudes. Proponemos una unidad de systemd en cada instancia, ordenada después de `docker.service` (`After=`) para que se detenga antes que Docker, cuyo `ExecStop`:

1. Haga que la aplicación responda 503 en `/health`, sin dejar de atender las demás solicitudes.
2. Espere a que el ALB descarte el nodo: 2 chequeos fallidos cada 5 s más un margen (unos 15 s).
3. Recién entonces detenga los contenedores.

Con esto **esperamos eliminar los 502 de un apagado ordenado. No elimina los errores de una caída abrupta** (corte de energía o de red, falla del kernel), donde no se ejecuta ningún paso de apagado.

Aspectos a resolver antes de implementarlo:

- El target group de frontend comprueba `/`, no `/health`: también debe fallar su chequeo.
- `/health` es pública a través del ALB, así que un cliente podría recibir ese 503 durante el drenaje. Conviene que los chequeos usen una ruta propia, no expuesta por las reglas del listener.
- Ni el backend ni Nginx tienen hoy un modo de drenaje; requiere cambios en ambos.
- No verificamos que un apagado forzado conceda los 15 s necesarios. `TimeoutStopSec` debe cubrirlos.
- En la corrida 1 el ALB siguió enviando tráfico después de ver el target descartado, por lo que el margen debe medirse.

## Reintento en el cliente (propuesta, no implementada)

Para los errores restantes, reintentar una vez los GET, que son idempotentes, ante 502, 504, error de conexión o espera agotada, con un límite por intento bastante menor que 10 s. No se aplicaría a `POST /api/v1/auth/login`, que no es idempotente y cuenta para el límite de intentos del WAF. A diferencia de las medidas anteriores, actúa sobre una solicitud que ya falló.

## Corrida 2 (después del despliegue)

- Mismos `sondeo.py` y `falla_y_seguimiento.py`, sin modificarlos, ejecutados desde `docs/evidencias/prueba2/corrida2/` como `../sondeo.py` y `../falla_y_seguimiento.py`. Mismos parámetros: 0,5 s, 10 s de espera, 60 s de línea base y 60 s posteriores.
- Antes de empezar: confirmar 2 instancias `InService`, una por zona, y los atributos nuevos en ambos target groups.
- Comparar fallas por código y por fase, ventana de fallas, p50 y p99 de las exitosas, detección y RTO, con su margen de muestreo.
- Límites: es una ejecución por configuración, y al cambiar dos cosas a la vez no se podrá atribuir con certeza la diferencia a una sola.
