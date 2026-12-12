# Prueba 2: comparación entre corridas

| Métrica | Corrida 1 | Corrida 2 |
|---|---|---|
| Health check (intervalo / timeout / umbral) | 10 s / 5 s / 2 | 5 s / 4 s / 2 |
| Algoritmo | `round_robin` | `least_outstanding_requests` |
| Solicitudes totales | 1068 | 1340 |
| **Fallas por la caída** | **50** | **18** |
| 502 | 14 | 14 |
| Sin respuesta en 10 s (504 / 460 en el ALB) | 36 (21 / 15) | 4 (2 / 2) |
| Errores DNS del cliente (ajenos a la caída) | 1 | 2 |
| Ventana de fallas | 25,5 s | 7,5 s |
| Solicitudes enviadas en la ventana | 104 | 32 |
| Última solicitud al nodo detenido (T0 +) | 27,4 s | 9,7 s |
| Ambos target groups descartan el nodo (T0 +) | 11,4 a 18,7 s (`unused`) | 7,8 a 15,1 s (`unhealthy`) |
| El ASG lanza el reemplazo (T0 +) | 26,8 s | 105,0 s |
| **RTO del nodo** | **131,3 a 138,5 s** | **199,2 a 206,5 s** |
| p50 / p99 de las exitosas | 477,1 / 558,9 ms | 513,9 / 554,7 ms |
| p50 / p99 de la línea base | 489,0 / 560,4 ms | 476,1 / 558,3 ms |
| p99 total | 10357,7 ms | 556,7 ms |
| RNF-05 (sin errores visibles) | No cumple | **No cumple** |

## Lectura

- Las fallas bajaron de 50 a 18 y la ventana de 25,5 a 7,5 s.
- La mejora está en las solicitudes sin respuesta (36 a 4). Los 502 no cambiaron (14), como anticipamos: ocurren mientras el sistema se apaga con los contenedores ya detenidos y el nodo rechaza las conexiones de inmediato.
- No podemos repartir la mejora entre los dos cambios, que se aplicaron juntos.
- El p99 total baja porque las fallas lentas pasan a ser menos del 1 % de las solicitudes; no indica un servicio más rápido.
- El p50 de las exitosas fue de 477,1 ms en la corrida 1 y de 513,9 ms en la corrida 2. Tratamos esos 37 ms como variación entre corridas, sin atribuirles causa.
- El RTO empeoró por la demora del ASG en retirar la instancia, cuya causa no determinamos. No tenemos evidencia de que se deba al cambio. El periodo de gracia no la explica (ver abajo).

## Verificación: el periodo de gracia no explica la diferencia de RTO

Evaluamos si la instancia de la corrida 2 seguía en el periodo de gracia (`HealthCheckGracePeriod` = 600 s) y la de la corrida 1 no, lo que haría incomparables los RTO. **Se descarta: ambas estaban dentro.**

| Dato | Corrida 1 | Corrida 2 |
|---|---|---|
| Instancia detenida | `i-0e107b6de5b3a4d49` | `i-0ef9974aa26587fe9` |
| `LaunchTime` | 16:15:31 | 16:49:33 |
| T0 | 16:20:59 | 16:55:36 |
| Antigüedad en T0 (desde `LaunchTime`) | 328 s | 363 s |

La gracia se cuenta desde que la instancia entra `InService`, algo después del `LaunchTime`, por lo que ambas antigüedades respecto de ese instante son aún menores.

Actividades del ASG que terminaron cada instancia (literal):

```
Description: Terminating EC2 instance: i-0e107b6de5b3a4d49
Cause:       At 2026-12-12T16:21:24Z an instance was taken out of service in response to an EC2 health check indicating it has been terminated or stopped.

Description: Terminating EC2 instance: i-0ef9974aa26587fe9
Cause:       At 2026-12-12T16:57:18Z an instance was taken out of service in response to an EC2 health check indicating it has been terminated or stopped.
```

En ambas actuó el chequeo de estado de EC2, no el de ELB. Según AWS, el periodo de gracia no frena ese caso: "if Amazon EC2 Auto Scaling detects that an instance is no longer in the Amazon EC2 `running` state, it immediately marks the instance `Unhealthy` and replaces it" (https://docs.aws.amazon.com/autoscaling/ec2/userguide/health-check-grace-period.html). La documentación consultada no indica cuánto tarda en detectarlo.

## Límites

Una ejecución por configuración. Las instancias de la corrida 1 arrancaron con la sesión del Lab y las de la corrida 2 con la actualización gradual del despliegue. Ambas víctimas llevaban unos 5 a 6 minutos encendidas.

## Pendiente para cumplir el RNF-05

El drenaje en el apagado y el reintento en el cliente son propuestas sin implementar (`opciones_mitigacion.md`).
