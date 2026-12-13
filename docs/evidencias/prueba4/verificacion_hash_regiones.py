#!/usr/bin/env python3
"""Comprobamos hashes, encadenamiento de digests y cobertura de logs en todas las regiones.

Complementa a validate-logs en las regiones donde el Lab nos deniega ListPublicKeys.
No verificamos la firma de los digests. Solo realizamos lecturas sobre el bucket.

Uso: verificacion_hash_regiones.py INICIO FIN   (UTC, 2026-12-11T23:00:00Z)
"""
import gzip
import hashlib
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import boto3

BUCKET = "finlogix-auditoria-693764518517"
BASE = "AWSLogs/693764518517/"

s3 = boto3.client("s3", region_name="us-east-1")


def fecha(texto, formato="%Y-%m-%dT%H:%M:%SZ"):
    return datetime.strptime(texto, formato).replace(tzinfo=timezone.utc)


def listar(prefijo):
    for pagina in s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=prefijo):
        for objeto in pagina.get("Contents", []):
            yield objeto["Key"]


def leer(clave):
    return gzip.decompress(s3.get_object(Bucket=BUCKET, Key=clave)["Body"].read())


def hora_de_clave(clave):
    marca = re.findall(r"_(\d{8}T\d{4,6}Z)", clave)[-1]
    return fecha(marca, "%Y%m%dT%H%M%SZ" if len(marca) == 16 else "%Y%m%dT%H%MZ")


def revisar(region, inicio, fin):
    dias = [inicio.date() + timedelta(days=n) for n in range((fin.date() - inicio.date()).days + 1)]
    claves = sorted(
        (c for d in dias for c in listar(f"{BASE}CloudTrail-Digest/{region}/{d:%Y/%m/%d}/")
         if inicio <= hora_de_clave(c) <= fin + timedelta(hours=1)),
        key=hora_de_clave)

    errores, referidos, validos, total = [], set(), 0, 0
    anterior = None
    for clave in claves:
        contenido = leer(clave)
        digest = json.loads(contenido)
        if digest["digestS3Object"] != clave:
            errores.append(f"digest movido: {clave}")
        if anterior and (digest["previousDigestS3Object"], digest["previousDigestHashValue"]) != anterior:
            errores.append(f"cadena rota antes de: {clave}")
        anterior = (clave, hashlib.sha256(contenido).hexdigest())
        for log in digest["logFiles"]:
            total += 1
            referidos.add(log["s3Object"])
            if hashlib.sha256(leer(log["s3Object"])).hexdigest() == log["hashValue"]:
                validos += 1
            else:
                errores.append(f"hash distinto: {log['s3Object']}")

    presentes = [c for d in dias for c in listar(f"{BASE}CloudTrail/{region}/{d:%Y/%m/%d}/")
                 if inicio <= hora_de_clave(c) <= fin]
    fin_cubierto = hora_de_clave(claves[-1]) if claves else None
    sin_digest = sorted((c for c in presentes if c not in referidos), key=hora_de_clave)
    return region, len(claves), fin_cubierto, total, validos, len(presentes), sin_digest, errores


def main():
    inicio, fin = fecha(sys.argv[1]), fecha(sys.argv[2])
    regiones = sorted(p["Prefix"].rstrip("/").rsplit("/", 1)[-1] for p in s3.list_objects_v2(
        Bucket=BUCKET, Prefix=f"{BASE}CloudTrail/", Delimiter="/")["CommonPrefixes"])
    with ThreadPoolExecutor(max_workers=8) as grupo:
        resultados = list(grupo.map(lambda r: revisar(r, inicio, fin), regiones))

    print(f"Ventana: {sys.argv[1]} a {sys.argv[2]}. Regiones con logs en el bucket: {len(regiones)}.")
    print(f"\n{'región':16}{'digests':>8}  {'último digest':22}{'logs en digests':>16}{'hash igual':>12}"
          f"{'logs en ventana':>17}{'sin digest':>12}{'errores':>9}")
    for region, n, cubierto, total, validos, presentes, sin_digest, errores in resultados:
        hasta = f"{cubierto:%Y-%m-%dT%H:%M:%SZ}" if cubierto else "ninguno"
        print(f"{region:16}{n:>8}  {hasta:22}{total:>16}{validos:>12}{presentes:>17}"
              f"{len(sin_digest):>12}{len(errores):>9}")

    print("\nLogs de la ventana que ningún digest referencia:")
    pendientes = [c for r in resultados for c in r[6]]
    print("\n".join(pendientes) if pendientes else "ninguno")
    print("\nErrores:")
    fallas = [e for r in resultados for e in r[7]]
    print("\n".join(fallas) if fallas else "ninguno")


if __name__ == "__main__":
    main()
