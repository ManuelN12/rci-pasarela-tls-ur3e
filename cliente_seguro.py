#!/usr/bin/env python3
"""
Cliente seguro del UR3e
=======================

El cliente de la práctica de TCP/IP (interfaz primaria del UR3e, puerto 30001) con el
transporte cambiado: por defecto habla TLS 1.3 con la pasarela; con --directo va al
robot por TCP sin cifrar, como antes, para comparar (C7).

Uso:
    python3 cliente_seguro.py                       menú
    python3 cliente_seguro.py angulos [--segundos 10]
    python3 cliente_seguro.py casa                  movej a la postura Home (pide confirmación)
    python3 cliente_seguro.py parar                 stopj
    python3 cliente_seguro.py orden "movej([...], a=0.5, v=0.3)"
    python3 cliente_seguro.py medir -n 20           tiempos de respuesta (C10)
    python3 cliente_seguro.py medir -n 20 --comparar   directo y a través de la pasarela
    ... --directo                                   cualquiera de ellas, directo al robot sin TLS
    ... --config config/cliente.casa.json           otra configuración (por defecto config/cliente.json)

La contraseña de la clave del cliente se pide sin mostrarla (C1) o se lee de la variable de
entorno CLIENTE_CLAVE. Nunca está en la configuración.
"""
from __future__ import annotations

import argparse
import csv
import getpass
import json
import os
import ssl
import statistics
import sys
import time
from math import degrees, pi
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA / "cliente"))

import ur_protocolo as ur                                   # noqa: E402  (sin cambios, C6)
from transporte import TransporteTCP, TransporteTLS         # noqa: E402
from ur_conexion import ConexionUR                          # noqa: E402

POSTURA_HOME = [0.0, -pi / 2, 0.0, -pi / 2, 0.0, 0.0]       # hombro y muñeca 1 a -90°
V_MAX = 0.3                                                 # rad/s  (límite para el robot real)
A_MAX = 0.5                                                 # rad/s²


# ---------------------------------------------------------------------------
# Configuración (C1)
# ---------------------------------------------------------------------------
def _ruta(valor: str) -> Path:
    p = Path(os.path.expanduser(valor))
    return p if p.is_absolute() else (CARPETA / p).resolve()


def cargar_configuracion(fichero: Path) -> dict:
    with open(fichero, encoding="utf-8-sig") as f:
        d = json.load(f)
    return {
        "pasarela": (d["pasarela"]["ip"], int(d["pasarela"]["puerto"])),
        "robot": (d["robot"]["ip"], int(d["robot"].get("puerto", 30001))),
        "ca": _ruta(d["tls"]["ca"]),
        "certificado": _ruta(d["tls"]["certificado"]),
        "clave": _ruta(d["tls"]["clave"]),
        "directo": d.get("modo", "pasarela") == "directo",
        "timeout_conexion": float(d.get("timeout_conexion_s", 5)),
    }


def crear_transporte_tls(cfg: dict) -> TransporteTLS:
    for nombre in ("ca", "certificado", "clave"):
        if not cfg[nombre].is_file():
            raise SystemExit(f"No existe {cfg[nombre]} (tls.{nombre} en la configuración).")
    desde_entorno = os.environ.get("CLIENTE_CLAVE")
    intentos = 1 if desde_entorno is not None else 3
    for i in range(intentos):
        contrasena = desde_entorno if desde_entorno is not None else getpass.getpass(
            f"Contraseña de {cfg['clave'].name}: ")
        try:
            return TransporteTLS(cfg["ca"], cfg["certificado"], cfg["clave"], contrasena)
        except ssl.SSLError as e:
            print(f"✗ No se puede cargar tu clave ({e.reason or e}): ¿contraseña incorrecta? ({i + 1}/{intentos})")
        finally:
            contrasena = None
    raise SystemExit(2)


class Destino:
    """Dónde y cómo conectarse: a la pasarela con TLS o al robot directamente."""

    def __init__(self, cfg: dict, directo: bool, transporte_tls: TransporteTLS | None = None):
        self.directo = directo
        if directo:
            self.ip, self.puerto = cfg["robot"]
            self.transporte = TransporteTCP()
        else:
            self.ip, self.puerto = cfg["pasarela"]
            self.transporte = transporte_tls or crear_transporte_tls(cfg)
        self.timeout = cfg["timeout_conexion"]

    @property
    def corto(self) -> str:
        return f"{'Directo (TCP)' if self.directo else 'Pasarela (TLS)'} {self.ip}:{self.puerto}"

    @property
    def texto(self) -> str:
        return f"{'ROBOT DIRECTO' if self.directo else 'PASARELA'} {self.ip}:{self.puerto} · {self.transporte.nombre}"

    def conexion(self) -> ConexionUR:
        # Igual que en primaria.py de la práctica de TCP/IP; solo se añade el transporte.
        return ConexionUR("cliente", self.ip, self.puerto, tam_cabecera=ur.CABECERA_PRIMARIA.size,
                          silencio_max=2.0, timeout_conexion=self.timeout, transporte=self.transporte)


def grados(q) -> str:
    return "  ".join(f"{degrees(v):8.2f}" for v in q)


# ---------------------------------------------------------------------------
# Leer el estado del robot (lo mismo que primaria.py --modo angulos)
# ---------------------------------------------------------------------------
def ver_angulos(destino: Destino, segundos: float | None) -> int:
    print(f"→ {destino.texto}")
    conexion = destino.conexion()
    fin = time.monotonic() + segundos if segundos else None
    ultimo = 0.0
    estaba_conectado = False
    try:
        while fin is None or time.monotonic() < fin:
            mensajes = conexion.leer()
            if conexion.conectado:
                estaba_conectado = True
            elif conexion.ultimo_error is not None and destino.transporte.es_fatal(conexion.ultimo_error):
                return 3          # certificados, versión...: reintentar no lo arregla (mensaje ya mostrado)
            elif estaba_conectado:
                if conexion.bytes_conexion == 0 and not destino.directo:
                    return 4      # la pasarela cerró justo después del handshake (mensaje ya mostrado)
                estaba_conectado = False
            for msg in mensajes:
                tipo = ur.tipo_mensaje(msg)
                if tipo == ur.MENSAJE_ROBOT:
                    m = ur.decodificar_mensaje_robot(msg)
                    if m.texto:
                        print(f"  [{m.nombre}] {m.texto}")
                elif tipo == ur.MENSAJE_ESTADO_ROBOT and time.monotonic() - ultimo >= 0.5:
                    estado = ur.decodificar_estado(msg)
                    if estado.q_actual:
                        ultimo = time.monotonic()
                        modo = estado.modo.nombre_modo if estado.modo else "—"
                        marcha = " · programa en marcha" if estado.modo and estado.modo.programa_en_marcha else ""
                        print(f"  q (°): {grados(estado.q_actual)}   modo {modo}{marcha}")
    except KeyboardInterrupt:
        print()
    finally:
        conexion.cerrar("fin de la lectura")
    return 0


# ---------------------------------------------------------------------------
# Enviar órdenes URScript (misma función enviar_orden de la práctica de TCP/IP)
# ---------------------------------------------------------------------------
def enviar(destino: Destino, orden: str) -> int:
    print(f"→ {destino.texto}\n  orden: {orden}")
    conexion = destino.conexion()
    t0 = time.perf_counter()
    ok = conexion.enviar_orden(orden)
    if ok:
        t = destino.transporte.tiempos
        print(f"✓ orden enviada · conexión TCP {t.get('tcp_ms', 0):.1f} ms"
              + (f" · handshake TLS {t['tls_ms']:.1f} ms" if t.get("tls_ms") else "")
              + f" · total {1000 * (time.perf_counter() - t0):.0f} ms (incluye 0,3 s leyendo lo que envía el robot)")
    return 0 if ok else 5


def ir_a_casa(destino: Destino, sin_preguntar: bool) -> int:
    orden = f"movej([{', '.join(f'{v:.6f}' for v in POSTURA_HOME)}], a={A_MAX}, v={V_MAX})"
    if not sin_preguntar:
        r = input(f"El robot se moverá a Home ({grados(POSTURA_HOME)} °) a {V_MAX} rad/s. "
                  "¿Zona despejada y seta a mano? [s/N] ")
        if r.strip().lower() not in ("s", "si", "sí"):
            print("Cancelado.")
            return 0
    return enviar(destino, orden)


# ---------------------------------------------------------------------------
# C10: tiempo de respuesta de cada petición
# ---------------------------------------------------------------------------
def una_peticion(destino: Destino) -> dict:
    """Petición = abrir la conexión y recibir el primer estado del robot (con sus ángulos).

    Es lo que hace el cliente cada vez que empieza a leer y cada vez que envía una orden
    (una conexión nueva por orden). Se mide por fases: TCP, handshake TLS y primer estado.
    """
    t0 = time.perf_counter()
    sock = destino.transporte.conectar(destino.ip, destino.puerto, destino.timeout)
    t_conectado = time.perf_counter()
    try:
        sock.settimeout(destino.timeout)
        buffer = ur.BufferTramas(ur.CABECERA_PRIMARIA.size)
        while True:
            trozo = sock.recv(65536)
            if not trozo:
                raise ConnectionError(destino.transporte.describir_cierre(sin_datos=True))
            buffer.agregar(trozo)
            for msg in buffer.mensajes():
                if ur.tipo_mensaje(msg) == ur.MENSAJE_ESTADO_ROBOT and ur.decodificar_estado(msg).q_actual:
                    t_estado = time.perf_counter()
                    return {"tcp_ms": destino.transporte.tiempos.get("tcp_ms", 0.0),
                            "tls_ms": destino.transporte.tiempos.get("tls_ms", 0.0),
                            "primer_estado_ms": (t_estado - t_conectado) * 1000,
                            "total_ms": (t_estado - t0) * 1000}
    finally:
        destino.transporte.cerrar(sock)


def medir(destinos: list, n: int) -> int:
    columnas = ("tcp_ms", "tls_ms", "primer_estado_ms", "total_ms")
    resultados = {d.corto: [] for d in destinos}
    print(f"Midiendo {n} peticiones por destino (petición = conectar + recibir el primer estado)...")
    for i in range(n):
        for d in destinos:                      # alternando, para que les afecte igual la carga del equipo
            try:
                resultados[d.corto].append(una_peticion(d))
            except (OSError, ConnectionError) as e:
                print(f"✗ {d.texto}: {d.transporte.describir_error(e, d.ip, d.puerto) if isinstance(e, OSError) else e}")
                return 6
            time.sleep(0.2)                     # no saturar al robot con conexiones
    carpeta = CARPETA / "medidas"
    carpeta.mkdir(exist_ok=True)
    fichero = carpeta / f"tiempos_{time.strftime('%Y%m%d_%H%M%S')}.csv"
    with open(fichero, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["destino", "peticion", *columnas])
        for texto, filas in resultados.items():
            for i, fila in enumerate(filas, 1):
                w.writerow([texto, i, *(f"{fila[c]:.3f}" for c in columnas)])
    print(f"\n{'':32} {'TCP':>7} {'TLS':>7} {'1.er estado':>12} {'TOTAL':>7}   (ms: mediana [mín–máx])")
    for texto, filas in resultados.items():
        def med(c):
            v = [f[c] for f in filas]
            return f"{statistics.median(v):6.1f}"
        rango = [f["total_ms"] for f in filas]
        print(f"{texto:32} {med('tcp_ms'):>7} {med('tls_ms'):>7} {med('primer_estado_ms'):>12} "
              f"{med('total_ms'):>7}   [{min(rango):.1f}–{max(rango):.1f}]")
    print(f"\nDatos de cada petición en {fichero.relative_to(CARPETA)}")
    return 0


# ---------------------------------------------------------------------------
# Menú
# ---------------------------------------------------------------------------
def menu(cfg: dict, directo: bool) -> int:
    tls: list = []                               # el transporte TLS se crea una vez: una sola contraseña

    def destino_para(es_directo: bool) -> Destino:
        if es_directo:
            return Destino(cfg, True)
        if not tls:
            tls.append(crear_transporte_tls(cfg))
        return Destino(cfg, False, tls[0])

    destino = destino_para(directo)
    while True:
        print(f"\n=== Cliente seguro UR3e · {destino.texto} ===\n"
              "  1) Ver ángulos y modo del robot (10 s)\n"
              "  2) Mover a Home (movej lento)\n"
              "  3) Parar el robot (stopj)\n"
              "  4) Enviar una orden URScript\n"
              "  5) Medir tiempos de respuesta: directo y a través de la pasarela (20 peticiones)\n"
              f"  6) Cambiar a {'PASARELA (TLS)' if destino.directo else 'ROBOT DIRECTO (sin TLS)'}\n"
              "  0) Salir")
        opcion = input("Opción: ").strip()
        if opcion == "1":
            ver_angulos(destino, 10)
        elif opcion == "2":
            ir_a_casa(destino, sin_preguntar=False)
        elif opcion == "3":
            enviar(destino, "stopj(1.0)")
        elif opcion == "4":
            orden = input("URScript: ").strip()
            if orden:
                enviar(destino, orden)
        elif opcion == "5":
            medir([destino_para(True), destino_para(False)], 20)
        elif opcion == "6":
            destino = destino_para(not destino.directo)
        elif opcion == "0":
            return 0


# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Cliente seguro del UR3e (TLS a través de la pasarela)")
    ap.add_argument("--config", default=str(CARPETA / "config" / "cliente.json"))
    ap.add_argument("--directo", action="store_true", help="directo al robot por TCP, sin TLS (C7)")
    sub = ap.add_subparsers(dest="accion")
    a = sub.add_parser("angulos", help="ver ángulos y modo del robot")
    a.add_argument("--segundos", type=float, default=None)
    c = sub.add_parser("casa", help="movej a Home")
    c.add_argument("--si", action="store_true", help="no pedir confirmación")
    sub.add_parser("parar", help="stopj")
    o = sub.add_parser("orden", help="enviar URScript")
    o.add_argument("texto")
    m = sub.add_parser("medir", help="tiempos de respuesta (C10)")
    m.add_argument("-n", type=int, default=20)
    m.add_argument("--comparar", action="store_true", help="medir directo y a través de la pasarela")
    args = ap.parse_args(argv)

    try:
        cfg = cargar_configuracion(Path(args.config))
    except (OSError, KeyError, ValueError) as e:
        print(f"Error en la configuración ({args.config}): {e}", file=sys.stderr)
        return 1
    directo = args.directo or cfg["directo"]

    if args.accion is None:
        return menu(cfg, directo)
    if args.accion == "medir":
        if args.comparar:
            return medir([Destino(cfg, True), Destino(cfg, False)], args.n)
        return medir([Destino(cfg, directo)], args.n)
    destino = Destino(cfg, directo)
    if args.accion == "angulos":
        return ver_angulos(destino, args.segundos)
    if args.accion == "casa":
        return ir_a_casa(destino, args.si)
    if args.accion == "parar":
        return enviar(destino, "stopj(1.0)")
    if args.accion == "orden":
        return enviar(destino, args.texto)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print()
        sys.exit(130)
