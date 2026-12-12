#!/usr/bin/env python3
"""Detenemos la instancia de us-east-1a tras la linea base y seguimos la recuperacion."""
import json, os, signal, subprocess, sys, time
from datetime import datetime, timezone

ASG = "finlogix-asg-app"
pid_sondeo = int(sys.argv[1])


def ahora():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def aws(*args):
    return subprocess.run(["aws", *args, "--output", "json"], capture_output=True, text=True)


def consulta(*args):
    r = aws(*args)
    if r.returncode:
        raise RuntimeError(r.stderr.strip())
    return json.loads(r.stdout)


def grupo():
    return consulta("autoscaling", "describe-auto-scaling-groups",
                    "--auto-scaling-group-names", ASG)["AutoScalingGroups"][0]


linea = open("02_linea_tiempo.txt", "w")


def registrar(texto):
    linea.write(f"{ahora()} {texto}\n")
    linea.flush()
    print(f"{ahora()} {texto}", flush=True)


g = grupo()
originales = {i["InstanceId"]: i["AvailabilityZone"] for i in g["Instances"]}
victima = next(i for i, z in originales.items() if z == "us-east-1a")
tgs = {arn.split("/")[1].removeprefix("finlogix-tg-"): arn for arn in g["TargetGroupARNs"]}
previas = {a["ActivityId"] for a in consulta(
    "autoscaling", "describe-scaling-activities", "--auto-scaling-group-name", ASG)["Activities"]}
vistas = {}


def muestra():
    partes = []
    estados = {}
    for nombre, arn in sorted(tgs.items()):
        d = consulta("elbv2", "describe-target-health", "--target-group-arn", arn)
        estados[nombre] = {t["Target"]["Id"]: t["TargetHealth"]["State"]
                           for t in d["TargetHealthDescriptions"]}
        partes.append(nombre + "=[" + ", ".join(
            f"{t['Target']['Id']}:{t['TargetHealth']['State']}"
            + (f"({t['TargetHealth']['Reason']})" if t["TargetHealth"].get("Reason") else "")
            for t in d["TargetHealthDescriptions"]) + "]")
    inst = grupo()["Instances"]
    partes.append("asg=[" + ", ".join(
        f"{i['InstanceId']}:{i['AvailabilityZone']}:{i['LifecycleState']}:{i['HealthStatus']}"
        for i in inst) + "]")
    registrar("ESTADO " + " ".join(partes))
    for a in consulta("autoscaling", "describe-scaling-activities",
                      "--auto-scaling-group-name", ASG)["Activities"]:
        if a["ActivityId"] not in previas and vistas.get(a["ActivityId"], {}).get("StatusCode") != a["StatusCode"]:
            vistas[a["ActivityId"]] = a
            registrar(f"ACTIVIDAD inicio={a['StartTime']} estado={a['StatusCode']} "
                      f"descripcion=\"{a['Description']}\" causa=\"{a['Cause']}\"")
    return estados, inst


registrar(f"INICIO victima={victima} zona={originales[victima]} originales={json.dumps(originales)}")
# Esperamos los 60 s de linea base.
inicio = os.stat("01_sondeo.csv").st_birthtime
while time.time() - inicio < 61:
    muestra()
    time.sleep(2)

falla = open("03_falla.txt", "w")
t0 = ahora()
registrar(f"T0 stop-instances --force {victima}")
args = ["ec2", "stop-instances", "--instance-ids", victima, "--force"]
r = aws(*args)
falla.write(f"T0={t0}\n$ aws {' '.join(args)}\n{r.stdout}{r.stderr}codigo_salida={r.returncode}\n")
if r.returncode:
    args = ["ec2", "terminate-instances", "--instance-ids", victima]
    registrar(f"CAMBIO stop-instances fallo, usamos terminate-instances: {r.stderr.strip()}")
    r = aws(*args)
    falla.write(f"\n# stop-instances fallo; aplicamos terminate-instances a las {ahora()}\n"
                f"$ aws {' '.join(args)}\n{r.stdout}{r.stderr}codigo_salida={r.returncode}\n")
falla.close()
if r.returncode:
    os.kill(pid_sondeo, signal.SIGTERM)
    sys.exit("No fue posible provocar la falla")

limite, recuperado = time.monotonic() + 1200, False
while time.monotonic() < limite:
    ciclo = time.monotonic()
    try:
        estados, inst = muestra()
        nuevas = {i["InstanceId"] for i in inst if i["LifecycleState"] == "InService"} - set(originales)
        sanos = [{k for k, v in e.items() if v == "healthy"} for e in estados.values()]
        servicio = sum(i["LifecycleState"] == "InService" for i in inst)
        if nuevas and servicio == 2 and all(len(s) == 2 and nuevas <= s for s in sanos):
            registrar(f"RECUPERADO reemplazo={','.join(nuevas)}")
            recuperado = True
            break
    except RuntimeError as e:
        registrar(f"ERROR {e}")
    time.sleep(max(0, 2 - (time.monotonic() - ciclo)))

fin = time.monotonic() + 60
while time.monotonic() < fin:
    muestra()
    time.sleep(2)
os.kill(pid_sondeo, signal.SIGTERM)
registrar("FIN sondeo detenido" + ("" if recuperado else " SIN RECUPERACION en 20 min"))
