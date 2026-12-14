#!/usr/bin/env python3
"""
Servidor TCP de eco para la Fase 3: devuelve tal cual todo lo que recibe.

Hace de "robot" mientras se prueba la parte segura de la pasarela. Atiende a
varios clientes a la vez (un hilo por conexión) y escribe en pantalla cada
conexión y los bytes que pasan, para comprobar que la pasarela no modifica nada.

Uso:
    python3 herramientas/servidor_eco.py                 (127.0.0.1:5020)
    python3 herramientas/servidor_eco.py --puerto 5020 --ver-datos

Ctrl+C lo detiene y cierra las conexiones abiertas: es la forma de simular,
desde la pasarela, que "el robot se cae" con un cliente conectado.
"""
import argparse
import socket
import threading
import time


def atender(conexion: socket.socket, direccion, ver_datos: bool) -> None:
    etiqueta = f"{direccion[0]}:{direccion[1]}"
    total = 0
    print(f"{time.strftime('%H:%M:%S')} + conexión de {etiqueta}", flush=True)
    try:
        with conexion:
            while True:
                datos = conexion.recv(65536)
                if not datos:
                    break
                if ver_datos:
                    print(f"{time.strftime('%H:%M:%S')}   {etiqueta} → {len(datos)} B: {datos[:60]!r}", flush=True)
                conexion.sendall(datos)
                total += len(datos)
    except OSError as e:
        print(f"{time.strftime('%H:%M:%S')}   {etiqueta}: {type(e).__name__}", flush=True)
    print(f"{time.strftime('%H:%M:%S')} - {etiqueta} cerrada · {total} B devueltos", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description="Servidor TCP de eco")
    ap.add_argument("--ip", default="127.0.0.1")
    ap.add_argument("--puerto", type=int, default=5020)
    ap.add_argument("--ver-datos", action="store_true", help="muestra los primeros bytes de cada lectura")
    args = ap.parse_args()

    servidor = socket.create_server((args.ip, args.puerto))
    servidor.settimeout(0.5)   # en Windows, Ctrl+C no interrumpe un accept() bloqueado: despertar a menudo
    print(f"Servidor de eco en {args.ip}:{args.puerto}. Ctrl+C para detenerlo.", flush=True)
    try:
        while True:
            try:
                conexion, direccion = servidor.accept()
            except socket.timeout:
                continue
            conexion.settimeout(None)
            threading.Thread(target=atender, args=(conexion, direccion, args.ver_datos), daemon=True).start()
    except KeyboardInterrupt:
        print("\nServidor de eco detenido (se cierran todas las conexiones).")
    finally:
        servidor.close()


if __name__ == "__main__":
    main()
