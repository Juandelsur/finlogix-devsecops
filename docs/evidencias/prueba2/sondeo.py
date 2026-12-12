#!/usr/bin/env python3
"""Sondeamos /health y / cada 0,5 s y registramos cada respuesta en un CSV."""
import csv, signal, ssl, sys, threading, time, urllib.error, urllib.request
from datetime import datetime, timezone

dns, salida = sys.argv[1], sys.argv[2]
# Certificado autofirmado: omitimos la verificacion (equivalente a curl -k).
ctx = ssl._create_unverified_context()
fin = threading.Event()
candado = threading.Lock()
for s in (signal.SIGTERM, signal.SIGINT):
    signal.signal(s, lambda *_: fin.set())

archivo = open(salida, "w", newline="")
w = csv.writer(archivo, lineterminator="\n")
w.writerow(["utc", "ruta", "codigo", "latencia_ms", "error"])


def pedir(ruta):
    utc = datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    t = time.monotonic()
    codigo, error = 0, ""
    try:
        with urllib.request.urlopen(f"https://{dns}{ruta}", context=ctx, timeout=10) as r:
            r.read()
            codigo = r.status
    except urllib.error.HTTPError as e:
        codigo = e.code
    except Exception as e:
        error = f"{type(e).__name__}: {getattr(e, 'reason', e)}"
    ms = (time.monotonic() - t) * 1000
    with candado:
        w.writerow([utc, ruta, f"{codigo:03d}", f"{ms:.1f}", error])
        archivo.flush()


# Lanzamos cada solicitud en su propio hilo para que una respuesta lenta no frene el ritmo.
hilos, siguiente = [], time.monotonic()
while not fin.is_set():
    for ruta in ("/health", "/"):
        h = threading.Thread(target=pedir, args=(ruta,))
        h.start()
        hilos.append(h)
    siguiente += 0.5
    fin.wait(max(0, siguiente - time.monotonic()))
    hilos = [h for h in hilos if h.is_alive()]
for h in hilos:
    h.join()
archivo.close()
