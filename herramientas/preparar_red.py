#!/usr/bin/env python3
"""
Asistente "Preparar red": escribe config/pasarela.json y config/cliente.json para una
demostración con varios equipos (URSim en una VM, la pasarela y el cliente en otro PC).

    Equipo de la PASARELA (con el robot o URSim al lado):
        pregunta la IP de este equipo y la del robot, escribe pasarela.json y cliente.json
        (este último para el visor 3D en el mismo equipo), comprueba que el certificado de
        la pasarela vale para esa IP (SAN) y que se llega al robot.
    Equipo del CLIENTE (otro PC):
        pregunta la IP de la pasarela y la del robot, escribe cliente.json y comprueba que
        están los certificados y que se llega a la pasarela.

Solo escribe la configuración: no toca certificados ni claves.
"""
from __future__ import annotations

import json
import os
import socket
import ssl
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    CARPETA = Path(sys.executable).resolve().parent
else:
    CARPETA = Path(__file__).resolve().parent.parent
PKI = Path(os.path.expanduser("~/pki"))


def ips_locales() -> list:
    """IP de este equipo en la red. La primera es la que usa para salir (la ruta por defecto)."""
    ips = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))        # UDP: no envía nada, solo elige la interfaz
            ips.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips and not ip.startswith("127."):
                ips.append(ip)
    except OSError:
        pass
    return ips


def es_ip(texto: str) -> bool:
    try:
        socket.inet_aton(texto)
        return texto.count(".") == 3
    except OSError:
        return False


def preguntar_ip(pregunta: str, por_defecto: str | None = None) -> str:
    while True:
        extra = f" (Enter = {por_defecto})" if por_defecto else ""
        r = input(f"{pregunta}{extra}: ").strip() or (por_defecto or "")
        if es_ip(r):
            return r
        print("  No es una IP válida (ejemplo: 192.168.1.50).")


def san_del_certificado(crt: Path) -> list:
    """IP de la SAN del certificado (sin conectar a nada)."""
    try:
        datos = ssl._ssl._test_decode_cert(str(crt))   # lo usa la propia biblioteca ssl en sus pruebas
    except (OSError, ssl.SSLError, AttributeError):
        return []
    return [v for k, v in datos.get("subjectAltName", ()) if k == "IP Address"]


def probar_tcp(ip: str, puerto: int, que: str) -> bool:
    try:
        socket.create_connection((ip, puerto), timeout=3).close()
        print(f"  ✓ Se llega {que} ({ip}:{puerto})")
        return True
    except OSError as e:
        print(f"  ✗ NO se llega {que} ({ip}:{puerto}): {e.strerror or e}")
        return False


def escribir(nombre: str, datos: dict) -> None:
    destino = CARPETA / "config" / nombre
    destino.parent.mkdir(exist_ok=True)
    if destino.exists():
        destino.with_suffix(".json.anterior").write_text(destino.read_text(encoding="utf-8"), encoding="utf-8")
    destino.write_text(json.dumps(datos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"  ✓ Escrito config/{nombre}")


def config_cliente(ip_pasarela: str, ip_robot: str) -> dict:
    return {
        "_comentario": "Escrito por 'Preparar red'. La contraseña de la clave NO va aquí.",
        "pasarela": {"ip": ip_pasarela, "puerto": 3000},
        "robot": {"ip": ip_robot, "puerto": 30001},
        "tls": {"ca": "~/pki/publico/ca.crt", "certificado": "~/pki/cliente-a/cliente-a.crt",
                "clave": "~/pki/cliente-a/cliente-a.key"},
        "modo": "pasarela",
        "timeout_conexion_s": 5,
    }


def equipo_pasarela() -> None:
    ips = ips_locales()
    if ips:
        print("\nIP de este equipo: " + ", ".join(ips))
        print("  (usa la de la red donde está el otro PC; la de VirtualBox Host-Only suele ser 192.168.56.x)")
    mi_ip = preguntar_ip("IP de ESTE equipo, donde escuchará la pasarela", ips[0] if ips else None)
    ip_robot = preguntar_ip("IP del robot o de la VM de URSim (en URSim: terminal → ip a)")

    print()
    escribir("pasarela.json", {
        "_comentario": "Escrito por 'Preparar red'. La contraseña de la clave NO va aquí.",
        "escucha": {"ip": mi_ip, "puerto": 3000},
        "destino": {"ip": ip_robot, "puerto": 30001},
        "tls": {"ca": "~/pki/publico/ca.crt", "certificado": "~/pki/pasarela/pasarela.crt",
                "clave": "~/pki/pasarela/pasarela.key"},
        "autorizados": ["cliente-a"],
        "tiempos": {"handshake_s": 10, "conexion_destino_s": 5, "silencio_destino_s": 1.5},
        "max_clientes": 8,
        "registro": "registros/pasarela.log",
    })
    escribir("cliente.json", config_cliente(mi_ip, ip_robot))     # para el visor 3D en este equipo

    print("\nComprobaciones:")
    crt = PKI / "pasarela" / "pasarela.crt"
    if not crt.is_file():
        print(f"  ✗ No existe {crt}. Copia ahí la carpeta pasarela de tu PKI.")
    else:
        san = san_del_certificado(crt)
        if mi_ip in san:
            print(f"  ✓ El certificado de la pasarela vale para {mi_ip} (SAN: {', '.join(san)})")
        else:
            print(f"  ✗ El certificado de la pasarela NO vale para {mi_ip} (SAN: {', '.join(san) or '?'}).")
            print("    Los clientes lo rechazarían ('la IP no está en la SAN'). En Ubuntu:")
            print("      cd ~/pki")
            print(f"      bash \"<carpeta del repositorio>/pki/reemitir_pasarela.sh\" {mi_ip}")
            if sys.platform == "win32":
                print(f"      cp -r ~/pki/pasarela /mnt/c/Users/{os.environ.get('USERNAME', 'Usuario')}/pki/")
            print("    y vuelve a ejecutar 'Preparar red' para comprobarlo.")
    probar_tcp(ip_robot, 30001, "al robot (interfaz primaria)")
    print("\nSiguiente paso: lanzador → 1 (pasarela) con pasarela.json. Si Windows pregunta por el\n"
          "cortafuegos, PERMITIR (si la red es 'Pública', permitir también en redes públicas).\n"
          "En el OTRO PC: 'Preparar red' → equipo del cliente, con la IP de la pasarela "
          f"{mi_ip} y la del robot {ip_robot}.")


def equipo_cliente() -> None:
    ip_pasarela = preguntar_ip("\nIP de la PASARELA (el portátil donde se ejecuta)")
    ip_robot = preguntar_ip("IP del robot o de la VM de URSim (solo para comparar en modo directo)")
    print()
    escribir("cliente.json", config_cliente(ip_pasarela, ip_robot))
    print("\nComprobaciones:")
    for f in (PKI / "publico" / "ca.crt", PKI / "cliente-a" / "cliente-a.crt", PKI / "cliente-a" / "cliente-a.key"):
        print(f"  {'✓' if f.is_file() else '✗ falta'} {f}")
    for f in (PKI / "cliente-b" / "cliente-b.crt", PKI / "cliente-serverauth" / "cliente-serverauth.crt"):
        if not f.is_file():
            print(f"  (para las pruebas de la demostración falta {f})")
    if (PKI / "pasarela" / "pasarela.key").is_file() or (PKI / "ca-privado").exists():
        print("  ⚠ En este equipo hay claves que no le corresponden (pasarela.key o ca-privado): bórralas.")
    if probar_tcp(ip_pasarela, 3000, "a la pasarela"):
        print("\nSiguiente paso: lanzador → 2 (cliente) con cliente.json.")
    else:
        print("\n¿Está arrancada la pasarela? ¿Los dos equipos en la misma red? ¿Cortafuegos del portátil?")


def main() -> int:
    print("=== Preparar red ===\n"
          "  1) Este equipo tendrá la PASARELA (y el robot/URSim o el visor 3D)\n"
          "  2) Este equipo será solo el CLIENTE que da órdenes (otro PC)")
    r = input("Opción: ").strip()
    if r == "1":
        equipo_pasarela()
    elif r == "2":
        equipo_cliente()
    else:
        print("Opción no válida.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
