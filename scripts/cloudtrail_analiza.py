#!/usr/bin/env python3
"""Analizamos los eventos de CloudTrail de una ventana, leyendo los .json.gz del bucket de auditoría.

Generamos un CSV con el actor de cada evento y mostramos los conteos por actor, identidad y
error. Solo realizamos lecturas. Ocultamos las IP públicas y la sesión del Lab.

Uso:
  cloudtrail_analiza.py --inicio 2026-12-11T23:00:00Z --fin 2026-12-13T02:08:08Z --salida eventos.csv
"""
import argparse
import collections
import csv
import gzip
import ipaddress
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import boto3
from botocore.config import Config

COLUMNAS = ["eventTime", "eventSource", "eventName", "actor", "userAgent", "sourceIPAddress",
            "errorCode", "recurso", "identidad", "awsRegion", "eventID"]
SESION_LAB = re.compile(r"user\d+(=|%3D)[^/\s\"',]+")
IPV4 = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
CORREO = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
SERVICIOS = {"autoscaling.amazonaws.com": "autoscaling", "elasticloadbalancing.amazonaws.com": "elb"}
# Cuenta externa desde la que la plataforma del Lab asume sus roles.
CUENTA_PLATAFORMA = "117530877863"
FUNCION_ROTACION = "finlogix-rotacion-cognito"


def leer_eventos(s3, bucket, cuenta, inicio, fin):
    base = f"AWSLogs/{cuenta}/CloudTrail/"
    regiones = [p["Prefix"] for p in s3.list_objects_v2(Bucket=bucket, Prefix=base, Delimiter="/")["CommonPrefixes"]]
    # Incluimos el día siguiente al cierre para alcanzar las entregas tardías.
    primero = datetime.fromisoformat(inicio).date()
    ultimo = datetime.fromisoformat(fin).date() + timedelta(days=1)
    dias = [primero + timedelta(days=n) for n in range((ultimo - primero).days + 1)]
    claves = [o["Key"]
              for region in regiones for dia in dias
              for pagina in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=f"{region}{dia:%Y/%m/%d}/")
              for o in pagina.get("Contents", [])]

    def registros(clave):
        cuerpo = s3.get_object(Bucket=bucket, Key=clave)["Body"].read()
        return json.loads(gzip.decompress(cuerpo))["Records"]

    eventos, repetidos = {}, 0
    with ThreadPoolExecutor(max_workers=32) as grupo:
        for lote in grupo.map(registros, claves):
            for evento in lote:
                if inicio <= evento["eventTime"] <= fin:
                    repetidos += evento["eventID"] in eventos
                    eventos[evento["eventID"]] = evento
    ordenados = sorted(eventos.values(), key=lambda e: (e["eventTime"], e["eventID"]))
    return ordenados, len(claves), len(regiones), repetidos


def rol_y_sesion(evento):
    partes = evento.get("userIdentity", {}).get("arn", "").split(":assumed-role/")
    if len(partes) != 2:
        return "", ""
    rol, _, sesion = partes[1].rpartition("/")
    return rol, sesion


def identidad(evento):
    usuario = evento.get("userIdentity", {})
    rol, sesion = rol_y_sesion(evento)
    if rol:
        return f"{rol}/{sesion}"
    if usuario.get("type") == "AWSAccount":
        return f"cuenta:{usuario.get('accountId')}"
    if usuario.get("invokedBy"):
        return usuario["invokedBy"]
    if usuario.get("type") == "Unknown":
        return "sin-credenciales-iam"
    return usuario.get("arn") or usuario.get("type", "")


def funcion_cifrada(evento):
    contexto = (evento.get("requestParameters") or {}).get("encryptionContext") or {}
    return contexto.get("aws:lambda:FunctionArn", "").rpartition(":")[2]


def clasificar(evento):
    usuario = evento.get("userIdentity", {})
    invocado = usuario.get("invokedBy", "")
    rol, sesion = rol_y_sesion(evento)
    if "finlogix-pipeline" in evento.get("userAgent", ""):
        return "pipeline"
    if invocado == "cloudformation.amazonaws.com":
        return "cloudformation"
    if rol == "vocareum" or (usuario.get("type") == "AWSAccount" and usuario.get("accountId") == CUENTA_PLATAFORMA):
        return "plataforma-lab"
    if usuario.get("type") == "Unknown" and evento["eventSource"] == "cognito-idp.amazonaws.com":
        return "cognito-publico"
    if rol == "aws:ec2-instance" and re.fullmatch(r"i-[0-9a-f]+", sesion):
        return "nodo-ssm"
    if rol == "LabRole":
        if sesion.startswith("finlogix-carga-"):
            return "nodo-sesion-restringida"
        if re.fullmatch(r"i-[0-9a-f]+", sesion):
            return "nodo-instance-profile"
        # Lambda comprueba con una sesión temporal que el rol descifra las variables de la función.
        funcion = funcion_cifrada(evento) if sesion.startswith("awslambda_") else sesion
        if funcion == FUNCION_ROTACION:
            return "lambda-rotacion"
        if funcion.startswith("prueba-6r3-"):
            return "pruebas-equipo"
        if sesion == "MainMonitoringFunction":
            return "plataforma-lab"
    if invocado:
        return SERVICIOS.get(invocado, "servicio:" + invocado.removesuffix(".amazonaws.com").replace(" ", "-").lower())
    if rol == "voclabs" and SESION_LAB.fullmatch(sesion):
        return "operador"
    return "desconocido"


def resumir_agente(agente):
    agente = agente.lstrip("[")
    if agente.startswith("Mozilla/"):
        return "navegador"
    if agente.endswith(".amazonaws.com") or agente == "AWS Internal":
        return agente
    producto = agente.split(" ")[0]
    return f"{producto} app/finlogix-pipeline" if "finlogix-pipeline" in agente else producto


def recurso(evento):
    p = evento.get("requestParameters") or {}
    if p.get("bucketName"):
        objeto = p.get("key") or p.get("prefix")
        return f"{p['bucketName']}/{objeto}" if objeto else p["bucketName"]
    if p.get("secretId"):
        return p["secretId"]
    if p.get("roleArn"):
        return f"{p['roleArn']} sesion={p.get('roleSessionName', '')}"
    for clave in ("instancesSet", "instanceIds"):
        valor = p.get(clave)
        items = valor.get("items", []) if isinstance(valor, dict) else valor or []
        ids = [i.get("instanceId", "") if isinstance(i, dict) else i for i in items]
        if ids:
            return " ".join(ids)
    nombrados = [str(p[c]) for c in (
        "stackName", "changeSetName", "autoScalingGroupName", "targetGroupArn", "listenerArn",
        "loadBalancerArn", "functionName", "roleName", "policyArn", "userName", "userPoolId", "clientId",
        "logGroupName", "keyId", "instanceId", "trailName", "groupId", "vpcId", "name") if p.get(c)]
    if nombrados:
        return " ".join(nombrados[:2])
    # En los borrados por lote el objeto figura solo en resources, junto a su bucket.
    presentes = [r for r in evento.get("resources", []) if r.get("ARN")]
    objetos = [r["ARN"] for r in presentes if r.get("type") == "AWS::S3::Object"]
    if presentes:
        return " ".join(objetos or [r["ARN"] for r in presentes])
    return (p.get("encryptionContext") or {}).get("aws:lambda:FunctionArn", "")


class Mascara:
    """Sustituimos cada IP pública por una etiqueta estable y ocultamos la sesión del Lab."""

    def __init__(self, ip_operador):
        self.etiquetas = {ip_operador: "<ip-operador>"} if ip_operador else {}

    def _ip(self, texto):
        try:
            if not ipaddress.ip_address(texto).is_global:
                return texto
        except ValueError:
            return texto
        return self.etiquetas.setdefault(texto, f"<ip-publica-{len(self.etiquetas)}>")

    def __call__(self, texto):
        texto = CORREO.sub("<correo>", SESION_LAB.sub("<usuario-lab>", str(texto)))
        if ":" in texto and IPV4.search(texto) is None:
            return self._ip(texto)
        return IPV4.sub(lambda m: self._ip(m.group()), texto)


def ip_del_operador(eventos):
    directas = collections.Counter(
        e.get("sourceIPAddress") for e in eventos
        if clasificar(e) == "operador" and not e.get("userIdentity", {}).get("invokedBy"))
    return directas.most_common(1)[0][0] if directas else None


def origenes_conocidos(eventos, ip_operador):
    """Reunimos las IP que usan la Lambda de rotación y los nodos, además de la del operador."""
    origenes = {"operador": {ip_operador}, "lambda-rotacion": set(), "nodos": set()}
    for evento in eventos:
        if evento.get("userIdentity", {}).get("invokedBy"):
            continue
        actor = clasificar(evento)
        if actor == "lambda-rotacion":
            origenes[actor].add(evento.get("sourceIPAddress"))
        elif actor.startswith("nodo-"):
            origenes["nodos"].add(evento.get("sourceIPAddress"))
    return origenes


def construir_filas(eventos):
    """Devolvemos las filas ya enmascaradas y la máscara, para reutilizar sus etiquetas."""
    ip_operador = ip_del_operador(eventos)
    origenes = origenes_conocidos(eventos, ip_operador)
    mascara = Mascara(ip_operador)
    filas = []
    for evento in eventos:
        actor = clasificar(evento)
        quien = identidad(evento)
        if actor == "cognito-publico":
            # El origen es una inferencia por dirección IP; no hay identidad en el registro.
            origen = "+".join(n for n, ips in origenes.items() if evento.get("sourceIPAddress") in ips)
            quien = f"{quien}/origen={origen or 'sin-atribuir'}"
        fila = {
            "eventTime": evento["eventTime"], "eventSource": evento["eventSource"],
            "eventName": evento["eventName"], "actor": actor,
            "userAgent": resumir_agente(evento.get("userAgent", "")),
            "sourceIPAddress": evento.get("sourceIPAddress", ""), "errorCode": evento.get("errorCode", ""),
            "recurso": recurso(evento), "identidad": quien,
            "awsRegion": evento["awsRegion"], "eventID": evento["eventID"],
        }
        filas.append({columna: mascara(valor) for columna, valor in fila.items()})
    return filas, mascara


def agrupar_identidad(nombre):
    nombre = re.sub(r"/(finlogix-carga-)?i-[0-9a-f]+$", r"/\1i-*", nombre)
    return re.sub(r"/awslambda_\d+_\d+$", "/awslambda_*", nombre)


def informar(filas):
    conteo = collections.Counter(f["actor"] for f in filas)
    print("\nConteo por actor:")
    for actor, n in conteo.most_common():
        errores = sum(1 for f in filas if f["actor"] == actor and f["errorCode"])
        print(f"  {n:>6}  {actor:32} con error: {errores}")
    print(f"  {len(filas):>6}  total")

    print("\nDetalle por identidad de las categorías agrupadas:")
    for actor in ("plataforma-lab", "cognito-publico", "pruebas-equipo", "nodo-ssm", "lambda-rotacion"):
        identidades = collections.Counter(agrupar_identidad(f["identidad"]) for f in filas if f["actor"] == actor)
        print(f"\n  {actor}:")
        for nombre, n in identidades.most_common():
            print(f"    {n:>6}  {nombre}")

    pendientes = collections.Counter(f["identidad"] for f in filas if f["actor"] == "desconocido")
    print(f"\nActor desconocido: {sum(pendientes.values())} eventos.")
    for nombre, n in pendientes.most_common():
        print(f"    {n:>6}  {nombre}")

    errores = collections.Counter((f["actor"], f["errorCode"]) for f in filas if f["errorCode"])
    print(f"\nErrores por actor y errorCode ({sum(errores.values())}):")
    for (actor, codigo), n in sorted(errores.items(), key=lambda e: (e[0][0], -e[1], e[0][1])):
        print(f"  {n:>6}  {actor:28} {codigo}")


def cargar(inicio, fin, cuenta="693764518517", bucket="finlogix-auditoria-693764518517"):
    s3 = boto3.client("s3", region_name="us-east-1", config=Config(max_pool_connections=32))
    return leer_eventos(s3, bucket, cuenta, inicio, fin)


def main():
    opciones = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    opciones.add_argument("--inicio", required=True)
    opciones.add_argument("--fin", required=True)
    opciones.add_argument("--salida", required=True)
    args = opciones.parse_args()

    eventos, archivos, regiones, repetidos = cargar(args.inicio, args.fin)
    filas, _ = construir_filas(eventos)

    with open(args.salida, "w", newline="", encoding="utf-8") as salida:
        escritor = csv.DictWriter(salida, fieldnames=COLUMNAS, lineterminator="\n")
        escritor.writeheader()
        escritor.writerows(filas)

    print(f"Ventana: {args.inicio} a {args.fin}. Regiones: {regiones}. Archivos leídos: {archivos}.")
    print(f"Eventos en la ventana: {len(filas)} (entregas repetidas descartadas por eventID: {repetidos}).")
    informar(filas)


if __name__ == "__main__":
    main()
