# Iteración 6R-3d — Tres brechas antes de recrear el stack

Fecha: 2026-12-12 (horas UTC).

## 1. Detección de cambios contra el último despliegue exitoso

El job `cambios` toma como base el commit del último deployment del environment `produccion` que tuvo algún estado `success` (después pasa a `inactive`); sin despliegue previo, sin acceso a la API o con la base ausente del historial, ejecuta el flujo completo. Permiso añadido al job: `deployments: read`.

**Prueba** (`06_` y `07_`): el commit A (`7ed14c1`, cambios en `infra/`, Lambda y workflow) llegó a la espera de aprobación y se canceló, de modo que no se desplegó. El commit B (`b752438`, solo `README.md` y `docs/`) **sí solicitó despliegue**: el log muestra base `8022994` y los archivos de `infra/` entre los cambios. Así no se dejó `main` en mal estado: A pasó todos los gates; solo se omitió su despliegue.

## 2. Una instancia por zona

**Diagnóstico** (`04_`, `09_`, `11_`, ritmo de zonas por ronda):

| Dónde | Qué ocurrió |
|---|---|
| Actualización gradual de CloudFormation, despliegue 1 (01:16–01:21) | Los dos reemplazos cayeron en 1a (empate de zonas en el lanzamiento) y CloudFormation terminó la antigua de 1b: ambas en 1a de 01:20:48 a 01:21:09. El AZRebalance lanzó una en 1b (01:20:57) y terminó una de 1a (01:21:09). |
| Actualización gradual, despliegue 2 (01:47–01:52) | Quedó balanceada (1a, 1b). |
| Propagación de la Lambda, rotación 1 (01:52–01:59) | Ronda 1 correcta. En la ronda 2 el reemplazo cayó en 1a, otra vez junto a la nueva de la ronda 1; la Lambda retiró la antigua de 1b (01:57:44). AZRebalance lanzó una en 1b (01:57:56) y terminó una de 1a (01:58:06): ≈ 22 s con las dos únicas instancias en 1a. |
| Propagación de la Lambda, rotación 2 (02:13–02:19) | Ambas rondas correctas; zonas finales 1a y 1b. |

**Ocurre en ambos mecanismos, y la causa es la misma:** el ASG elige la zona del lanzamiento entre zonas empatadas y no se puede fijar dentro de lo que permite el Lab. En `UpdatePolicy` de CloudFormation no existe un ajuste que dirija la zona del reemplazo ni que elija qué antigua terminar. Observado: 3 de 7 reemplazos aprox. cayeron en la zona «equivocada».

**Defecto adicional encontrado en la Lambda** (rotación 1): contaba como «listo» al reemplazo sano de la ronda anterior y retiraba la antigua cuando el de la ronda en curso aún no estaba sano. Corregido: solo retira si después quedan al menos `MinSize` instancias sanas (`12_`: el test falla con el código anterior).

**Cambios en la Lambda** (`05_`, `12_`): (a) el reemplazo de referencia es el más reciente; (b) si no hay antigua en su zona y retirar otra dejaría dos nuevas en una zona, retira la nueva redundante sin reducir la capacidad para que el ASG relance en la zona libre; (c) comprobación de instancias sanas. Los tests (a)–(c) fallan con el código anterior.

**Verificación con rotación forzada** (`14_`–`16_`, código corregido): zonas por ronda registradas cada 3 s. Ronda 1: nueva en 1a, retirada la antigua de 1a. Ronda 2: nueva en 1b, retirada la antigua de 1b. Resultado: 1a y 1b, sin rebalanceo posterior; **mínimo de instancias sanas = 2 en 124 muestras** (InService y healthy en ambos target groups); sondeo al ALB: 645 peticiones, 0 inesperadas.

### Hallazgo: la ubicación del reemplazo no es controlable
- **Qué no se pudo verificar en vivo:** en la rotación 2 el ASG colocó bien ambos reemplazos, así que el caso «dos nuevas en la misma zona» (rama (b)) está probado solo con pruebas unitarias; no se forzó en producción.
- **Medición del desbalance real** (rotación 1, sin monitor de salud en ese momento): ≈ 22 s con las dos únicas instancias en 1a, sin errores en el sondeo (1407 peticiones, 0 inesperadas, abarcando despliegue y rotación). La cantidad de instancias sanas durante esos segundos no se midió en esa rotación; el defecto de salud de esa ronda es el que corrige el cambio (c).
- **Mitigación:** AZRebalance del ASG (activo) restablece una instancia por zona en segundos; el despliegue sigue lanzando antes de terminar, de modo que la capacidad nunca baja de 2 por esta causa. Riesgo residual: durante esa ventana de decenas de segundos una caída de la zona afectada dejaría al servicio con capacidad reducida.

## 3. Negación de borrado en todos los buckets

Política `DenegarAccionesDestructivasDesdeInstancias` (`DeleteBucket`, `DeleteObjectVersion`, `PutBucketPolicy`, condición `aws:userid` = `<RoleId LabRole>:i-*` o `:finlogix-carga-*`) en los cinco buckets. Los stacks permanentes se aplicaron por CLI con change set previo (`02_`, `03_`): solo cambiaba la política. Hallazgo menor: el primer change set de `finlogix-auditoria` incluía además `Tags` porque omití `--tags Proyecto=FinLogix`; lo descarté sin ejecutar y quedó documentado en README.

**Línea base** (`01_`): solo el bucket de artefactos denegaba; los otros cuatro autorizaban las tres acciones. **Después** (`13_`, SSM Run Command con las credenciales del instance profile): **15 de 15 denegadas**. **No se rompió la escritura:** ALB, WAF, S3 access logs y CloudTrail siguieron entregando objetos tras aplicar las políticas, `LatestDeliveryError` vacío y el pipeline (incluida la carga del código de la Lambda al bucket de código) pasó.

## Despliegues del pipeline
Run `48914451788` (commit `b752438`) y run `48916652325` (commit `37108cc`), ambos aprobados y exitosos.

## Limitaciones
- La rama (b) de zonas solo se probó con pruebas unitarias.
- Sin monitor de salud en la rotación 1, el mínimo de instancias sanas de esa ventana no está medido; sí en la rotación 2.
