# Iteración 5a.1 — Diagnóstico de timeouts durante la actualización gradual

## 1. Línea base (sin cambios, sin despliegue en curso)

Sondeo a `https://<ALB>/health` con `curl -k --max-time 5`, aprox. 1 vez por
segundo durante 5 minutos reales (300s de reloj; con el round-trip de cada
`curl` más `sleep 1`, resultan ~192 intentos). Archivo crudo:
`5a1_sondeo_linea_base.csv`.

- Total de intentos: 192
- No-200: 0
- Timeouts (código `000`, sin respuesta en 5s): 0
- Percentiles de `time_total`: p50=0.470s p90=0.556s p95=0.561s p99=0.586s
  (min=0.447s max=0.588s)

Conclusión parcial: en reposo, sin ningún reemplazo de instancias en curso,
el camino cliente→ALB es estable y rápido. Cero fallas en 192 intentos.

## 2. Contraste con los logs de acceso del ALB durante la actualización anterior

La actualización gradual previa (la que registró los 16 timeouts del
cliente) quedó identificada en los eventos de CloudFormation:

- `UPDATE_IN_PROGRESS` inicia: `2026-12-07T03:04:14Z`
- `UPDATE_COMPLETE`: `2026-12-07T03:08:20Z`
- Secuencia real del ASG (confirmada con `describe-scaling-activities` /
  stack events): **termina primero, lanza después** en cada lote —
  `Terminating instance(s) [...]; replacing with 1 new instance(s)` ocurre
  antes de que exista la instancia de reemplazo. Hueco de ~1 instancia
  InService durante aprox. 116s (primer lote) y 113s (segundo lote), es
  decir, casi toda la ventana de actualización (241s) corrió con una sola
  instancia sirviendo tráfico.

Se descargaron y decodificaron los logs de acceso del ALB
(`s3://finlogix-logs-<cuenta>/alb/.../2026/12/07/..._0305Z_*.log.gz` y
`..._0310Z_*.log.gz`, ambos nodos del ALB) correspondientes a esa ventana.

Nota sobre la prueba original: no se conservó el script ni el CSV crudo de
esa prueba (no está en `docs/evidencias/`, ni en el historial de shell de
esta máquina). No podemos confirmar con certeza que usara exactamente
`curl -k --max-time 5` a 1 req/s. Lo que sigue en esta sección se apoya en
dos fuentes objetivas que no dependen de eso: los logs del ALB (que no
dependen del comando del cliente) y la aritmética de la ventana de tiempo
(87 llegadas + 16 timeouts reportados ≈ duración real de la ventana, bajo
el supuesto de que cada timeout agota un `--max-time` de 5s). Esa
aritmética es consistente con la metodología pedida para esta iteración,
pero es una reconstrucción, no una verificación directa del comando
original.

Resultado del contraste, filtrando solo peticiones a `/health` entre
`03:04:14Z` y `03:08:21Z`:

- Peticiones `/health` registradas por el ALB en la ventana: **87**
- `elb_status_code` distinto de 200: **0**
- `target_status_code` ausente o `-1`: **0**
- Tiempo de procesamiento del backend (`target_processing_time`): entre
  0.000s y 0.015s en el 100% de los casos — sin signos de saturación ni de
  cola en la única instancia que quedaba en servicio durante el hueco.
- Separación entre peticiones consecutivas registradas: mínimo 1.49s,
  promedio 2.80s, máximo 6.97s. Seis intervalos superan 4.5s (4.7, 4.9,
  6.5, 7.0, 4.8 y 6.9s) — compatibles con un intento de 5s (timeout del
  cliente) más ~1s de espera entre intentos, intercalado entre dos
  peticiones que sí llegaron. Si se asume que el cliente lanzó un intento
  cada ~1.5s (como en la línea base) y hubo 16 timeouts de 5s cada uno
  intercalados, el total esperado es 87×1.5s + 16×6s ≈ 226.5s, muy cercano
  a los 241s reales de la ventana — consistente con la cifra de 16 timeouts
  reportada por el cliente.

**Ningún timeout del cliente aparece en los logs del ALB.** Ni como
`elb_status_code` no-200, ni como `target_status_code` ausente, ni como una
petición de alta latencia. Las 87 peticiones que sí llegaron al ALB se
resolvieron todas en 200 con latencia de servidor despreciable, incluso
durante los 229 de los 241 segundos en que solo una instancia estaba
InService.

## 3. Causa raíz

La evidencia no respalda un hueco de capacidad del lado del servidor como
causa de los 16 timeouts:

- El ALB nunca devolvió un error ni dejó una petición de `/health` sin
  destino sano durante la ventana completa de la actualización.
- La única instancia que quedó en servicio en cada lote respondió en
  milisegundos a las 87 peticiones que le llegaron — ningún indicio de
  saturación con una carga de este tamaño (un `curl` cada 1-2s).
- Los 16 timeouts no dejan ningún rastro en el ALB: no llegaron a
  completarse como petición HTTP desde el punto de vista del balanceador.
  Eso ubica la falla en el tramo cliente→ALB (DNS, TCP/TLS, red local),
  antes de que el ALB llegue a procesar la petición.
- La línea base (sin ningún despliegue en curso, mismo cliente, misma red)
  no registró ningún timeout en 192 intentos, con p99 de 0.586s. Si el
  hueco de capacidad fuera la causa, se esperaría ver timeouts o al menos
  latencia elevada en los logs del ALB durante la ventana de actualización;
  no se observa ninguna de las dos cosas.

Conclusión: la causa dominante es una **medición/condición del lado del
cliente o de la red** (conexiones TLS nuevas por cada `curl`, sin reuso,
jitter de red hacia `us-east-1`), no el hueco de capacidad de "termina
primero, lanza después" del ASG. El hueco de capacidad existe y es real
(~229 de 241s con una sola instancia), pero en esta prueba no generó
ningún error ni demora visible en el ALB.

Dato a favor de seguir endureciendo el ASG igual: aunque esta prueba no
muestra fallas de servidor, el hueco de capacidad de "termina antes de
lanzar" sigue siendo una ventana de menor disponibilidad real (una sola AZ
sirviendo tráfico durante ~113-116s por lote) y un cambio a "lanza antes de
terminar" la elimina sin costo relevante en este entorno. Pero como fix
específico para estos 16 timeouts, los datos no lo confirman como causa.

## 4. Test A — se repite la actualización con la configuración actual

Para verificar si los 16 timeouts son reproducibles, se forzó una nueva
actualización gradual bajo la configuración sin cambios (`MaxBatchSize: 1`,
`MinInstancesInService: 1`, `MaxSize: 2`) — mismo patrón "termina primero,
lanza después" — mientras corría el mismo sondeo que la línea base
(`curl -k --max-time 5`, 1 req/s, 8 minutos de margen). El disparo del
reemplazo fue un cambio inocuo de comentario en el `UserData` (ninguna
imagen, parámetro ni comportamiento de la aplicación cambió), solo para
generar una nueva versión de la plantilla de lanzamiento.

Ventana real de la actualización (eventos de CloudFormation):
`2026-12-07T03:38:57Z` → `2026-12-07T03:43:11Z` (~254s), con el mismo hueco
de una sola instancia InService por lote que en la prueba original.

Resultado del cliente (`5a2_test_a_cliente.csv`):

- Total de intentos: 308
- No-200: 0
- Timeouts: **0**
- Percentiles: p50=0.469s p90=0.559s p95=0.562s p99=0.580s (min=0.438s
  max=0.856s)

Resultado del ALB para esa ventana (`/health`, filtrado a
`03:38:57Z`–`03:43:12Z`):

- Peticiones registradas: 162
- `elb_status_code` ≠ 200: 0
- `target_status_code` ausente/`-1`: 0
- `target_processing_time` máximo: 0.001s
- Separación entre peticiones: mínimo 1.49s, máximo 1.86s, promedio 1.57s —
  sin ningún salto mayor a 4.5s (cero timeouts intercalados).

**Los 16 timeouts no se repitieron.** Bajo la misma configuración, el mismo
cliente y el mismo tipo de hueco de capacidad, esta repetición salió
perfecta — igual de limpia que la línea base. Esto refuerza la conclusión
de la sección 3: el hueco de capacidad de una sola instancia no es, por sí
mismo, causa suficiente ni reproducible de los timeouts; lo que ocurrió en
la prueba original parece haber sido una condición puntual del lado del
cliente/red, no un defecto determinístico de esta configuración del ASG.

## 5. Cambio aplicado — lanza antes de termina

Se modificó `infra/template.yaml` (`AutoScalingGroupApp`):

- `MaxSize`: 2 → **3** (permite una tercera instancia temporal durante el
  reemplazo)
- `UpdatePolicy.AutoScalingRollingUpdate.MinInstancesInService`: 1 → **2**
  (nunca menos de las dos instancias habituales en servicio)
- `MaxBatchSize` se mantiene en 1

Verificación de cupo en el Lab: `servicequotas:GetServiceQuota` está
denegado en este rol (`AccessDeniedException`), pero el atributo de cuenta
heredado `max-instances` (vía `aws ec2 describe-account-attributes
--attribute-names max-instances`) reporta **20**, bien por encima de las 3
instancias que se necesitan durante el reemplazo. La propia prueba B
confirmó en la práctica que el Lab permitió levantar la tercera instancia
sin fricción.

## 6. Test B — se repite la prueba tras el cambio

Mismo sondeo que las pruebas anteriores, disparando otra actualización
(otro cambio inocuo de comentario en `UserData`, sin tocar imágenes ni
parámetros) bajo la nueva política.

Secuencia real de actividades del ASG (eventos de CloudFormation),
confirmando que lanza antes de terminar:

```
03:48:27  Rolling update initiated. ... keeping at least 2 instance(s) in service.
03:48:27  Temporarily setting autoscaling group MinSize and DesiredCapacity to 3.
03:48:43  New instance(s) added to autoscaling group - Waiting on 1 resource signal(s).
03:50:24  Received SUCCESS signal with UniqueId i-070d3aefddc088529
03:50:25  Terminating instance(s) [i-0d78d4bf485d06119]; replacing with 1 new instance(s).
03:50:40  Successfully terminated instance(s) [i-0d78d4bf485d06119] (Progress 50%).
03:50:40  New instance(s) added to autoscaling group - Waiting on 1 resource signal(s).
03:52:21  Received SUCCESS signal with UniqueId i-004f909607a2d403f
03:52:22  Terminating instance(s) [i-08f054b98bea782cf]; replacing with 0 new instance(s).
03:52:24  Successfully terminated instance(s) [i-08f054b98bea782cf] (Progress 100%).
03:52:26  UPDATE_COMPLETE (AutoScalingGroupApp)
```

En cada lote, la instancia nueva se lanza, arranca Docker, trae ambas
imágenes y emite `cfn-signal SUCCESS` **antes** de que se toque la
instancia antigua — nunca se bajó de 2 instancias InService. Estado final
confirmado: `MinSize=2`, `MaxSize=3`, `DesiredCapacity=2`, 2 instancias
`InService` (una por AZ).

Resultado del cliente (`5a3_test_b_cliente.csv`):

- Total de intentos: 310
- No-200: 0
- Timeouts: **0**
- Percentiles: p50=0.468s p90=0.554s p95=0.560s p99=0.569s (min=0.443s
  max=0.581s)

Resultado del ALB para la ventana `03:48:27Z`–`03:52:28Z`:

- Peticiones registradas: 155
- `elb_status_code` ≠ 200: 0
- `target_status_code` ausente/`-1`: 0
- `target_processing_time` máximo: 0.019s
- Separación entre peticiones: mínimo 1.49s, máximo 1.65s, promedio 1.55s —
  sin ningún salto mayor a 4.5s.

## 7. Tabla comparativa

| Medición                                   | Intentos | No-200 | Timeouts | p50 (s) | p90 (s) | p95 (s) | p99 (s) | max (s) |
|---------------------------------------------|---------:|-------:|---------:|--------:|--------:|--------:|--------:|--------:|
| Reposo (línea base, sin despliegue)         |      192 |      0 |        0 |   0.470 |   0.556 |   0.561 |   0.586 |   0.588 |
| Actualización original (1 nodo, 16 timeouts)|     ~103*|      0**|      16* |       — |       — |       — |       — |       — |
| Test A — repetición, 1 nodo (config actual) |      308 |      0 |        0 |   0.469 |   0.559 |   0.562 |   0.580 |   0.856 |
| Test B — repetición, 2 nodos (lanza-antes)  |      310 |      0 |        0 |   0.468 |   0.554 |   0.560 |   0.569 |   0.581 |

\* La fila de la actualización original no tiene CSV crudo del cliente;
"~103 intentos" y "16 timeouts" son la cifra reportada más la
reconstrucción de la sección 2 (87 peticiones vistas por el ALB + 16
timeouts). No hay percentiles de `time_total` porque no se conservó esa
medición.
\*\* 0 no-200 **en el ALB**, para las 87 peticiones que sí llegaron.

## 8. Conclusión final

- En reposo, con un solo nodo durante el reemplazo (configuración
  original) o con dos nodos durante el reemplazo (lanza-antes-de-terminar),
  el ALB y el backend respondieron siempre 200, siempre en milisegundos.
  Ninguna de las tres mediciones repetidas en esta iteración mostró timeouts
  ni errores.
- Los 16 timeouts de la prueba original no se lograron reproducir bajo la
  misma configuración (Test A) ni dejaron nunca rastro alguno en los logs
  del ALB. La causa más probable sigue siendo una condición puntual del
  lado del cliente o de la red hacia `us-east-1` (TLS sin reutilizar
  conexión, jitter de red), no un defecto determinístico del ASG.
- Aun así, se aplicó el cambio a "lanza antes de termina"
  (`MaxSize: 3`, `MinInstancesInService: 2`) porque elimina un hueco de
  disponibilidad real — durante el reemplazo original, el servicio
  dependía de una sola instancia/AZ durante ~113-116s por lote; con el
  cambio, nunca hay menos de dos instancias en servicio. Se verificó en la
  práctica (Test B) que el Lab permite la tercera instancia temporal y que
  la secuencia de actividades del ASG lanza y señaliza la instancia nueva
  antes de tocar la antigua.
