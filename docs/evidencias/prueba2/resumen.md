# Prueba 2: alta disponibilidad ante la caída de una instancia

Fecha: 12 de diciembre de 2026. Horas en UTC. T0 = **16:20:59.336**.

Falla aplicada: `aws ec2 stop-instances --force` sobre `i-0e107b6de5b3a4d49` (us-east-1a). Ninguna SCP lo bloqueó, por lo que no usamos `terminate-instances` (`03_falla.txt`). No modificamos la infraestructura ni la plantilla.

## Resultado

El servicio siguió respondiendo por el DNS del ALB, pero **no sin errores**. El ASG repuso el nodo y, a más tardar **2 min 18,5 s** después de T0, había otra vez 2 targets healthy en ambos target groups.

### Desviación frente al RNF-05

El RNF-05 pide que detener un nodo no produzca errores visibles. **No se cumple:** hubo **50 solicitudes fallidas en una ventana de unos 26 s** (16:21:00.808 a 16:21:26.313), de las 104 enviadas en ella: 14 respuestas 502 y 36 sin respuesta en 10 s. El total del CSV es 51, porque incluye un error DNS del cliente ajeno a la caída. Las opciones de mitigación están en `opciones_mitigacion.md`; ninguna estaba aplicada durante la corrida 1.

## Estado previo

ASG `finlogix-asg-app` con 2 instancias `InService` (`i-0e107b6de5b3a4d49` en us-east-1a, `i-031c496780a86c5a6` en us-east-1b) y 2 targets `healthy` en cada target group (`00_estado_previo.txt`). Ambas instancias habían arrancado a las 16:15:31, unos 5 min antes de T0.

## Solicitudes

Sondeo desde el equipo local, GET a `/health` y `/` cada 0,5 s, una conexión nueva por solicitud, sin verificación del certificado y con 10 s de espera máxima. Duración: 16:19:53.806 a 16:24:20.309 (65 s de línea base y 61 s tras la recuperación).

| Cifra | Valor |
|---|---|
| Total de solicitudes | 1068 (534 por ruta) |
| Respuestas 200 | 1017 |
| Distintas de 200 | **51** (4,78 %) |
| Sin respuesta en 10 s (`000`) | 36 (`/health` 17 y `/` 19) |
| 502 | 14 (7 por ruta) |
| Error de resolución DNS en el cliente (`000`) | 1 (`/`) |
| Primera falla | 16:21:00.808, `/health`, 502 |
| Última falla atribuible a la caída | 16:21:26.313, `/`, sin respuesta |
| Última falla del CSV | 16:23:00.809, `/`, error DNS |

El error de las 16:23:00 (`nodename nor servname provided`, 4,6 ms) ocurrió en el equipo local: la solicitud no llegó al ALB. No determinamos su causa. Lo incluimos en los totales.

En el CSV, las filas siguen el orden en que terminó cada solicitud y la marca de tiempo es la de envío.

### Latencias (ms, percentil por rango más cercano)

Solicitudes exitosas (200), que describen la latencia que percibió quien obtuvo respuesta:

| Conjunto | n | p50 | p99 | Máxima |
|---|---|---|---|---|
| **Todas las exitosas** | 1017 | **477,1** | **558,9** | 960,4 |
| Antes de T0 (línea base, todas exitosas) | 264 | 489,0 | 560,4 | 576,2 |

Total, con las fallas incluidas. El p99 de unos 10,4 s no mide lentitud del servicio: lo determinan las 36 solicitudes que agotaron la espera de 10 s del cliente.

| Conjunto | n | p50 | p99 | Máxima |
|---|---|---|---|---|
| Todas | 1068 | 514,0 | 10357,7 | 10377,5 |
| `/health` | 534 | 517,5 | 10357,8 | 10377,5 |
| `/` | 534 | 486,3 | 10355,5 | 10377,0 |

## Línea de tiempo desde T0

| Hora | T0 + | Hito |
|---|---|---|
| 16:20:59.336 | 0 s | T0: `stop-instances --force` |
| 16:21:00.808 | 1,5 s | Primer 502 |
| 16:21:07.747 | 8,4 s | Último 502 (hora del ALB) |
| 16:21:08.204 | 8,9 s | Primera solicitud que termina en 504 en el ALB |
| 16:21:18.084 | **≤ 18,7 s** | **Detección:** primera muestra en que el target no está healthy (`unused`, `Target.InvalidState`) en ambos target groups |
| 16:21:21.659 | 22,3 s | El ASG muestra la instancia `Unhealthy` |
| 16:21:24.290 | 25,0 s | El ASG la retira (chequeo de estado de EC2) |
| 16:21:26.092 | **26,8 s** | **El ASG lanza el reemplazo** `i-04e9c051bcb4638ca` (us-east-1a) |
| 16:21:26.708 | 27,4 s | Creación de la última solicitud que el ALB envía al nodo caído (`request_creation_time`) |
| 16:21:29.313 | 30,0 s | Target antiguo en `draining` |
| 16:21:32.967 | 33,6 s | Reemplazo `InService` en el ASG; en los target groups, `initial` |
| 16:21:47.828 | 48,5 s | Reemplazo `unhealthy` (`Target.FailedHealthChecks`) mientras arranca |
| 16:22:03.698 | 64,4 s | Termina la actividad de terminación |
| 16:23:05.245 | 125,9 s | Primera solicitud del sondeo atendida por el reemplazo |
| 16:23:07.173 | 127,8 s | Reemplazo healthy en el target group de frontend |
| 16:23:17.836 | **≤ 138,5 s** | **Reemplazo healthy en ambos: 2 instancias sanas (RTO del nodo)** |
| 16:24:20.549 | 201,2 s | Fin del sondeo |

### Margen de error del seguimiento

Programamos el seguimiento cada 2 s, pero las llamadas a la CLI lo alargaron: la mediana entre muestras fue de 3,7 s y el máximo de 7,1 s. Además, cada muestra se fecha **al terminar** sus consultas. Por eso un cambio de estado visto en una muestra pudo ocurrir en cualquier momento de las dos vueltas anteriores, hasta unos 7,4 s antes de la hora anotada.

| Instante | Intervalo desde T0 |
|---|---|
| Detección (target health deja de ser healthy) | entre 11,4 y 18,7 s |
| RTO del nodo (2 sanas en ambos target groups) | entre 2 min 11,3 s y 2 min 18,5 s |

Las horas de las actividades del ASG y de los access logs las registra AWS y no tienen este margen. En los logs, el reemplazo atendió su primera solicitud de frontend a los 125,9 s y de backend a los 135,9 s.

- El ASG decidió el reemplazo a los 25,0 s.
- El target antiguo nunca pasó por `unhealthy`: EC2 cambió de estado antes y quedó como `unused`.

## Diagnóstico de los 502 y 504

Los access logs del ALB contienen 1067 de las 1068 solicitudes (falta la del error DNS): 1017 con 200, 14 con 502, 21 con 504 y 15 con 460 (`05_alb_access_logs.txt`). Las 36 sin respuesta del CSV corresponden a los 21 504 y 15 460.

Las 50 respuestas fallidas tenían como destino el nodo detenido (`10.20.10.10`, puertos 8080 y 8081). En todas, los tres tiempos del ALB son `-1` y no hay código de destino: la solicitud no llegó a la aplicación.

**Fase 1: 14 respuestas 502, de 16:21:01.235 a 16:21:07.747.** El ALB respondió en 2 a 15 ms: el nodo rechazaba la conexión de inmediato. La causa es que `--force` no cortó la instancia de golpe. La consola (`04_consola_instancia.txt`) muestra que las interfaces de Docker se desactivan cerca del segundo 324 desde el arranque y que la máquina se apaga en el 331. Hubo así unos 7 s con el sistema operativo encendido y los contenedores ya detenidos, lo que coincide con los 6,5 s de 502. La marca epoch de los registros `audit` de la consola permite fecharlo: contenedores detenidos cerca de las 16:21:01.2 y apagado a las 16:21:08.7.

**Fase 2: 21 504 y 15 460, solicitudes creadas entre 16:21:08.204 y 16:21:26.708.** Con la máquina apagada, nadie contestaba la conexión y el ALB esperó su límite de 10 s antes de responder 504. El cliente también esperaba 10 s: cuando cortó primero, el ALB registró 460. Ambos códigos son la misma falla; cuál aparece depende de qué límite venció antes. Con un cliente más paciente, esperamos que los 460 hubieran sido 504.

**Por qué el ALB seguía enviando tráfico.** Hasta la detección, el target figuraba `healthy`. El chequeo de salud (cada 10 s, 2 fallos) necesita unos 20 s para descartar un nodo, y el cambio de estado se adelantó a él.

**El envío continuó después de la detección, y no es un efecto de la medición.** La última solicitud al nodo detenido se creó a las 16:21:26.708 (`request_creation_time`, no la hora de término, que fue 10 s posterior). La detección ocurrió entre las 16:21:10.719 y las 16:21:18.084. El desfase es, por tanto, de **8,6 a 16,0 s**: el margen de muestreo no lo reduce por debajo de 8,6 s. La diferencia entre el reloj local y el de AWS es menor que 0,5 s (entre el envío del sondeo y la creación en el ALB median de 0,37 a 0,47 s). Además, el ALB siguió repartiendo al nodo detenido en proporción similar: 12 de 26 solicitudes entre las 16:21:18.084 y las 16:21:24.290, 3 de 8 hasta las 16:21:26.708 y 0 de 53 después.

Es un comportamiento observado; **su causa no está determinada**.

Los logs registran un solo destino por solicitud fallida: el ALB no la reintentó en el nodo sano.

## Alcance y limitaciones

- Es una sola ejecución; las cifras no son un promedio.
- La falla incluyó un apagado ordenado del sistema operativo. No representa un corte abrupto de energía o de red, en el que no esperaríamos la fase de 502.
- El cliente usó casi siempre el mismo nodo del ALB (1060 de 1067 solicitudes). Las 7 atendidas por el otro respondieron 200.
- Probamos la caída de una instancia, no la de una zona de disponibilidad completa.
- Mientras el reemplazo arrancaba, quedó un solo nodo atendiendo.

## Mitigación (no probada en la corrida 1)

La comparación de opciones, la recomendación y el diff propuesto están en `opciones_mitigacion.md`. El reintento en el cliente queda como propuesta, sin implementar.

## Corrida 2

Tras aplicar la mitigación repetimos la prueba: ver `corrida2/resumen.md` y `comparacion.md`.

## Archivos

| Archivo | Contenido |
|---|---|
| `00_estado_previo.txt` | Salida literal del estado previo |
| `01_sondeo.csv` | Una fila por solicitud |
| `02_linea_tiempo.txt` | Muestras de target health y actividades del ASG |
| `03_falla.txt` | Comando de la falla y su salida |
| `04_consola_instancia.txt` | Consola de la instancia detenida |
| `05_alb_access_logs.txt` | Extracto de los access logs, sin IP públicas |
| `opciones_mitigacion.md` | Comparación de opciones y cambio propuesto |
| `sondeo.py`, `falla_y_seguimiento.py` | Scripts usados |
