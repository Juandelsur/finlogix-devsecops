#!/usr/bin/env python3
"""Extraemos los eventos clave de la Prueba 4 y calculamos las tablas del resumen.

Usamos el enmascarado del analizador, por lo que las etiquetas de IP coinciden con 02_eventos.csv.
Además ocultamos el identificador de la llave de acceso temporal.

Uso: extrae_eventos_clave.py INICIO FIN CARPETA_SALIDA
"""
import collections
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import cloudtrail_analiza as ct  # noqa: E402


def p(evento):
    return evento.get("requestParameters") or {}


def entre(evento, desde, hasta):
    return f"2026-12-{desde}" <= evento["eventTime"][:19] <= f"2026-12-{hasta}"


def llamada(nombre, desde="11T23:00:00", hasta="13T02:08:08", **condiciones):
    def cumple(evento, actor):
        if evento["eventName"] not in nombre.split() or not entre(evento, desde, hasta):
            return False
        if "actor" in condiciones and actor != condiciones["actor"]:
            return False
        if "region" in condiciones and evento["awsRegion"] != condiciones["region"]:
            return False
        if "texto" in condiciones and condiciones["texto"] not in json.dumps(p(evento)):
            return False
        if "error" in condiciones and not evento.get("errorCode"):
            return False
        return True
    return cumple


# Cada entrada: (etiqueta, criterio, cuántos registros tomamos; None son todos).
CLAVES = [
    ("Destrucción del stack finlogix", llamada("DeleteStack", texto="stack/finlogix/") , None),
    ("Destrucción del stack finlogix", llamada("DeleteStack", texto='"finlogix"'), None),
    ("Recreación del stack finlogix: change set", llamada("CreateChangeSet", "12T13:06:00", "12T13:07:00", texto='"finlogix"'), None),
    ("Recreación del stack finlogix: ejecución", llamada("ExecuteChangeSet", "12T13:06:00", "12T13:07:00"), None),
    ("Recreación del stack finlogix: creación de la VPC", llamada("CreateVpc", "12T13:06:00", "12T13:10:00", actor="cloudformation"), 1),
    ("Despliegue del pipeline (HSTS): ejecución", llamada("ExecuteChangeSet", "13T01:50:00", "13T01:51:00", actor="pipeline"), None),
    ("Despliegue del pipeline (HSTS): código con el SHA", llamada("UpdateFunctionCode20150331v2", "13T01:50:00", "13T01:51:00"), None),
    ("Despliegue del pipeline (HSTS): PutObject en deployments/<sha>/", llamada("PutObject", "13T01:55:00", "13T01:56:00", actor="pipeline", texto="template.yaml"), None),
    ("Lectura del secreto por la sesión restringida", llamada("GetSecretValue", "12T13:00:00", "13T02:08:08", actor="nodo-sesion-restringida"), 1),
    ("Rotación del secreto", llamada(
        "RotateSecret RotationStarted PutSecretValue AddUserPoolClientSecret UpdateSecretVersionStage "
        "RotationSucceeded DeleteUserPoolClientSecret", "12T00:44:00", "12T00:50:00"), None),
    ("Prueba 2: detención forzada", llamada("StopInstances", actor="operador"), None),
    ("Prueba 2: cambio de target groups entre corridas", llamada("ModifyTargetGroupAttributes", "12T16:49:00", "12T16:50:00"), None),
    ("Despliegue del pipeline (HSTS): atributo del listener", llamada("ModifyListenerAttributes"), None),
    ("Prueba 3: borrado de bucket denegado (instance profile)", llamada("DeleteBucket", "12T17:51:50", "12T17:54:50", actor="nodo-instance-profile", error=True), None),
    ("Prueba 3: borrado de bucket denegado (sesión restringida)", llamada("DeleteBucket", "12T17:51:50", "12T17:54:50", actor="nodo-sesion-restringida", error=True), None),
    ("Prueba 3: CreateRole denegado", llamada("CreateRole", "12T17:54:00", "12T17:55:00", error=True), None),
    ("Prueba 3: CreateVirtualMFADevice denegado", llamada("CreateVirtualMFADevice", "12T17:54:00", "12T17:55:00", error=True), None),
    ("Prueba 3: StartInstanceRefresh denegado", llamada("StartInstanceRefresh", "12T17:54:00", "12T17:55:00", error=True), None),
    ("Prueba 3: DescribeVpcs en sa-east-1 denegado", llamada("DescribeVpcs", "12T17:54:00", "12T17:55:00", region="sa-east-1", error=True), None),
    ("Prueba 3: restauración en pruebas/restauracion/", llamada(
        "PutObject DeleteObject GetObject CopyObject", "12T17:54:00", "12T17:55:00", actor="operador", texto="pruebas/restauracion/"), None),
    ("Plataforma del Lab: StopInstances", llamada("StopInstances", actor="plataforma-lab"), None),
    ("Operador: escalado del ASG a cero antes de una detención", llamada("UpdateAutoScalingGroup", "12T13:53:00", "12T13:53:26", actor="operador"), None),
    ("Arranque fallido con la sesión del Lab cerrada", llamada("Decrypt", "12T20:11:05", "13T01:31:00", error=True), 1),
]

# Ventanas de las pruebas de permisos registradas en docs/evidencias.
PRUEBAS = [
    ("6R-3a, permisos", "12T00:23:00", "12T00:25:00"),
    ("6R-3d, línea base", "12T01:32:00", "12T01:33:00"),
    ("6R-3d, después del cambio", "12T02:01:00", "12T02:03:00"),
    ("Prueba 3", "12T17:51:50", "12T17:54:50"),
]
DENEGADO = ("AccessDenied", "Client.UnauthorizedOperation")
SIN_SUBCONFIGURACION = (
    "NoSuchCORSConfiguration", "NoSuchWebsiteConfiguration", "ReplicationConfigurationNotFoundError",
    "MetadataConfigurationNotFound", "V1APIsNotAllowed", "NoSuchLifecycleConfiguration", "NoSuchBucketPolicy")


def enmascarar(valor, mascara):
    if isinstance(valor, dict):
        return {k: "<access-key-id>" if k == "accessKeyId" else enmascarar(v, mascara) for k, v in valor.items()}
    if isinstance(valor, list):
        return [enmascarar(v, mascara) for v in valor]
    return mascara(valor) if isinstance(valor, str) else valor


def grupo_cloudformation(evento):
    codigo, nombre = evento["errorCode"], evento["eventName"]
    if codigo in SIN_SUBCONFIGURACION or (codigo.startswith("WAFNonexistent") and nombre == "GetLoggingConfiguration"):
        return "1. lectura de una subconfiguración que el recurso no tiene"
    if codigo == "AccessDenied":
        return "2. lectura que el Lab no permite"
    if codigo in ("Client.DependencyViolation", "BucketNotEmpty", "Client.RequestLimitExceeded",
                  "Client.InvalidPermission.NotFound"):
        return "4. operación que no se completó al primer intento"
    return "3. comprobación de un recurso aún no creado o ya eliminado"


def tabla(titulo, contador):
    print(f"\n== {titulo} ({sum(contador.values())})")
    for clave, n in sorted(contador.items(), key=lambda c: tuple(map(str, c[0]))):
        print(f"{n:>6}  " + " | ".join(str(x) for x in clave))


def main():
    inicio, fin, carpeta = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    eventos, *_ = ct.cargar(inicio, fin)
    filas, mascara = ct.construir_filas(eventos)
    actores = [f["actor"] for f in filas]

    seleccion, vistos = [], set()
    for etiqueta, criterio, cuantos in CLAVES:
        hallados = [e for e, a in zip(eventos, actores) if criterio(e, a)][:cuantos]
        for evento in hallados:
            if evento["eventID"] not in vistos:
                vistos.add(evento["eventID"])
                seleccion.append((etiqueta, evento))
    faltan = {c[0] for c in CLAVES} - {etiqueta for etiqueta, _ in seleccion}
    if faltan:
        sys.exit(f"Sin registros para: {sorted(faltan)}")

    salida = {
        "ventana": [inicio, fin],
        "enmascarado": "IP públicas como etiquetas, sesión del Lab como <usuario-lab> y accessKeyId oculto.",
        "eventos": [{"clave": etiqueta, "registro": enmascarar(evento, mascara)}
                    for etiqueta, evento in sorted(seleccion, key=lambda s: s[1]["eventTime"])],
    }
    (carpeta / "03_eventos_clave.json").write_text(
        json.dumps(salida, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"03_eventos_clave.json: {len(seleccion)} registros")

    tabla("eventos por eventSource y eventName",
          collections.Counter((f["eventSource"].split(".")[0], f["eventName"]) for f in filas))

    cfn = [(e, f) for e, f in zip(eventos, filas) if f["actor"] == "cloudformation" and f["errorCode"]]
    tabla("errores de cloudformation por grupo", collections.Counter((grupo_cloudformation(e),) for e, _ in cfn))
    tabla("errores de cloudformation, detalle", collections.Counter(
        (grupo_cloudformation(e), e["errorCode"], e["eventName"]) for e, _ in cfn))

    # Comprobamos si cada operación del grupo 4 terminó con éxito más tarde.
    print("\n== operaciones de cloudformation que no se completaron al primer intento")
    pendientes = {}
    for e, _ in cfn:
        if grupo_cloudformation(e).startswith("4."):
            pendientes.setdefault((e["eventName"], e["errorCode"], json.dumps(p(e), sort_keys=True)), []).append(e)
    for (nombre, codigo, parametros), lista in pendientes.items():
        exito = next((x for x in eventos if x["eventName"] == nombre and not x.get("errorCode")
                      and x["eventTime"] >= lista[-1]["eventTime"] and json.dumps(p(x), sort_keys=True) == parametros), None)
        print(f"  {lista[0]['eventTime']}  {nombre} {codigo} x{len(lista)}  "
              f"éxito posterior con los mismos parámetros: {exito['eventTime'] if exito else 'no registrado'}")

    def prueba(evento):
        return next((n for n, desde, hasta in PRUEBAS if entre(evento, desde, hasta)), "resto")

    nodos = [(e, f) for e, f in zip(eventos, filas) if f["actor"].startswith("nodo-") and f["errorCode"]]
    tabla("errores de los nodos por prueba", collections.Counter((f["actor"], prueba(e)) for e, f in nodos))
    tabla("errores de nodo-instance-profile, detalle", collections.Counter(
        (prueba(e), e["errorCode"], e["eventName"]) for e, f in nodos if f["actor"] == "nodo-instance-profile"))

    de_prueba3 = [(e, f) for e, f in zip(eventos, filas)
                  if f["errorCode"] and prueba(e) == "Prueba 3"
                  and f["actor"] in ("operador", "nodo-instance-profile", "nodo-sesion-restringida")]
    tabla("Prueba 3, intentos denegados", collections.Counter(
        (f["actor"], f["eventName"], f["errorCode"], f["awsRegion"]) for _, f in de_prueba3 if f["errorCode"] in DENEGADO))
    tabla("Prueba 3, otros errores de la misma ventana", collections.Counter(
        (f["actor"], f["eventName"], f["errorCode"]) for _, f in de_prueba3 if f["errorCode"] not in DENEGADO))
    ids = {f["eventID"] for _, f in de_prueba3}
    tabla("errores fuera de la Prueba 3, por actor", collections.Counter(
        (f["actor"],) for f in filas if f["errorCode"] and f["eventID"] not in ids))

    secretos = [(e, f) for e, f in zip(eventos, filas) if e["eventName"] in ("GetSecretValue", "BatchGetSecretValue")]
    tabla("GetSecretValue por actor", collections.Counter(
        (f["actor"], f["recurso"].split(":secret:")[-1] or "(sin parámetros en el registro)", f["errorCode"] or "con éxito")
        for _, f in secretos))
    tabla("GetSecretValue con error, por etapa solicitada", collections.Counter(
        (f["actor"], p(e).get("versionStage", "(sin etapa)"), f["errorCode"]) for e, f in secretos if f["errorCode"]))
    print("\n== lecturas del instance profile y del operador (hora, actor, identidad, recurso, resultado)")
    for _, f in secretos:
        if f["actor"] in ("nodo-instance-profile", "operador"):
            print(f"  {f['eventTime']}  {f['actor']}  {re.sub(r'i-[0-9a-f]+', 'i-*', f['identidad'])}  "
                  f"{f['recurso'].split(':secret:')[-1]}  {f['errorCode'] or 'con éxito'}")

    print("\n== cambios de stack (hora, actor, evento, stack, SHA en el código de la Lambda)")
    for i, (e, f) in enumerate(zip(eventos, filas)):
        if e["eventName"] not in ("ExecuteChangeSet", "CreateStack", "UpdateStack", "DeleteStack"):
            continue
        sha = ""
        if f["actor"] == "pipeline":
            for x in eventos[i:]:
                clave = p(x).get("s3Key") or (p(x).get("code") or {}).get("s3Key", "")
                if x["eventName"].startswith(("CreateFunction", "UpdateFunctionCode")) and "rotacion-cognito/" in clave:
                    sha = clave.rsplit("/", 1)[-1].removesuffix(".zip")
                    break
        nombre = str(p(e).get("stackName", "")).split("stack/")[-1].split("/")[0]
        print(f"  {e['eventTime']}  {f['actor']:10} {e['eventName']:17} {nombre:20} {sha}")

    print("\n== primer PutObject del pipeline en cada deployments/<sha>/")
    subidas = {}
    for e, f in zip(eventos, filas):
        clave = str(p(e).get("key", ""))
        if e["eventName"] == "PutObject" and f["actor"] == "pipeline" and clave.startswith("deployments/"):
            subidas.setdefault(clave.split("/")[1], e["eventTime"])
    for sha, hora in subidas.items():
        print(f"  {hora}  {sha}")


if __name__ == "__main__":
    main()
