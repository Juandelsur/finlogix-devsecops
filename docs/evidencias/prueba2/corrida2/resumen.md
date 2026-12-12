# Prueba 2, corrida 2: health check cada 5 s y `least_outstanding_requests`

Fecha: 12 de diciembre de 2026. Horas en UTC. T0 = **16:55:36.006**.

Mismos scripts (`../sondeo.py` y `../falla_y_seguimiento.py`, sin cambios) y parámetros que en la corrida 1. Falla: `stop-instances --force` sobre `i-0ef9974aa26587fe9` (us-east-1a), sin bloqueo de SCP. La comparación está en `../comparacion.md`.

## Configuración verificada antes de la prueba

Commit `51af61d`, desplegado por el pipeline (run 48999228188). En ambos target groups: intervalo 5 s, timeout 4 s, umbrales 2/2 y `least_outstanding_requests`. 2 instancias `InService`, una por zona, y 2 targets `healthy` en cada target group (`00_estado_previo.txt`).

## Resultado

El **RNF-05 sigue sin cumplirse**: fallaron 18 solicitudes a causa de la caída, en una ventana de 7,5 s (16:55:37.855 a 16:55:45.360), de las 32 enviadas en ella.

| Cifra | Valor |
|---|---|
| Total de solicitudes | 1340 (16:54:31.355 a 17:00:05.847) |
| Respuestas 200 | 1320 |
| Distintas de 200 | **20** |
| 502 | 14 (7 por ruta) |
| Sin respuesta en 10 s | 4 (2 por ruta) |
| Error de resolución DNS en el cliente | 2 (16:55:19.360, antes de T0, y 16:58:28.851) |
| Primera y última falla del CSV | 16:55:19.360 y 16:58:28.851 (ambas DNS) |
| Primera y última falla por la caída | 16:55:37.855 y 16:55:45.360 |
| p50 / p99 de las exitosas | 513,9 / 554,7 ms (máxima 1031,0) |
| p50 / p99 / máxima, total | 513,9 / 556,7 / 10348,0 ms |

Los dos errores DNS no llegaron al ALB y no determinamos su causa.

## Línea de tiempo desde T0

Los estados de target health llevan el margen de muestreo (cada muestra se fecha al terminar sus consultas); las actividades del ASG y los access logs no.

| Hito | T0 + |
|---|---|
| Primer 502 | 1,8 s |
| Target de frontend `unhealthy` (`Target.FailedHealthChecks`) | entre 4,2 y 11,5 s |
| Target de backend `unhealthy`: **ambos target groups lo descartan** | entre 7,8 y 15,1 s |
| Última solicitud enviada al nodo detenido (`request_creation_time`) | 9,7 s |
| El ASG retira la instancia (chequeo de estado de EC2) | 102,7 s |
| El ASG lanza `i-0f96346784f039acb` | 105,0 s |
| Primera solicitud atendida por el reemplazo | 203,2 s |
| **2 targets healthy en ambos target groups (RTO del nodo)** | entre 199,2 y 206,5 s |

## Diagnóstico

Los access logs contienen 1338 solicitudes (las 1340 menos los 2 errores DNS): 1320 con 200, 14 con 502, 2 con 504 y 2 con 460 (`05_alb_access_logs.txt`). Las 18 fallidas iban al nodo detenido y ninguna llegó a la aplicación.

- **502 (16:55:38.296 a 16:55:44.251):** la consola (`04_consola_instancia.txt`) fecha la caída de las interfaces de Docker cerca de las 16:55:38.1 y el apagado a las 16:55:45.6. En ese lapso el sistema seguía encendido sin contenedores y rechazaba las conexiones. Las horas se obtienen de la marca epoch de los registros `audit`.
- **504 y 460 (4 solicitudes, creadas entre 16:55:45.241 y 16:55:45.749):** conexiones sin contestar; el ALB o el cliente agotaron los 10 s. Después no envió más solicitudes al nodo.

## Observación: el ASG tardó más en reaccionar

El ASG retiró la instancia a los 102,7 s (25,0 s en la corrida 1), aunque la máquina se apagó unos 10 s después de T0. En ambas corridas la víctima estaba dentro del periodo de gracia de 600 s y el motivo registrado fue el chequeo de estado de EC2. **No determinamos la causa de la demora.** El reemplazo tardó en quedar sano unos 100 s desde su lanzamiento, algo menos que en la corrida 1, así que el aumento del RTO se debe a la reacción del ASG. Durante ese tiempo quedó un solo nodo atendiendo.
