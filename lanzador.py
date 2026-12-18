"""Punto de entrada único para el ejecutable (PyInstaller), como en el visualizador del UR3e.

Con doble clic muestra un menú. Desde una consola se le pasan las mismas opciones que a los scripts:

    pasarela_tls_ur3e pasarela --config config/pasarela.json
    pasarela_tls_ur3e cliente  --config config/cliente.json angulos --segundos 5
    pasarela_tls_ur3e cliente  --config config/cliente.json --sin-certificado angulos
    pasarela_tls_ur3e falso --quieto
    pasarela_tls_ur3e eco --ver-datos

En Linux no hace falta el ejecutable (solo se usa la biblioteca estándar): python3 lanzador.py
Cada programa sigue siendo el mismo módulo: aquí solo se elige cuál ejecutar y con qué argumentos.
Para tener pasarela, cliente y robot falso a la vez, se abre el lanzador tres veces (tres ventanas).
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    CARPETA = Path(sys.executable).resolve().parent
else:
    CARPETA = Path(__file__).resolve().parent
    sys.path.insert(0, str(CARPETA / "cliente"))

PROGRAMAS = {
    # orden: (módulo, descripción, prefijo de sus ficheros de configuración o None)
    "pasarela": ("pasarela", "Pasarela TLS (servidor TLS 1.3 :3000 → robot)", "pasarela"),
    "cliente": ("cliente_seguro", "Cliente seguro del UR3e (menú: ángulos, Home, tiempos, pruebas)", "cliente"),
    "falso": ("herramientas.robot_falso", "Robot falso (imita la interfaz primaria del UR3e, :30001)", None),
    "eco": ("herramientas.servidor_eco", "Servidor de eco (Fase 3)", None),
    "red": ("herramientas.preparar_red", "Preparar red: URSim, pasarela y cliente en equipos distintos", None),
}


def ejecutar(orden: str, argumentos: list) -> int:
    modulo, _, _ = PROGRAMAS[orden]
    sys.argv = [f"pasarela_tls_ur3e {orden}"] + argumentos   # el argparse de cada programa lee sys.argv
    resultado = importlib.import_module(modulo).main()
    return resultado if isinstance(resultado, int) else 0


def elegir_configuracion(prefijo: str) -> list:
    # Los *.ejemplo.json son plantillas para copiar en el laboratorio, no para usarlas tal cual
    ficheros = sorted(f for f in (CARPETA / "config").glob(f"{prefijo}*.json") if "ejemplo" not in f.name)
    if not ficheros:
        print(f"No hay ficheros config/{prefijo}*.json junto al programa.")
        return []
    print(f"\nConfiguraciones en config/:")
    for i, f in enumerate(ficheros, 1):
        print(f"  {i}. {f.name}")
    eleccion = input(f"Elige [1-{len(ficheros)}] (Enter = 1): ").strip() or "1"
    if not eleccion.isdigit() or not 1 <= int(eleccion) <= len(ficheros):
        print("Opción no válida.")
        return []
    return ["--config", str(ficheros[int(eleccion) - 1])]


def menu() -> int:
    print("Pasarela TLS para el UR3e · Redes de Comunicación Industriales")
    print(f"Carpeta: {CARPETA}\n")
    ordenes = list(PROGRAMAS)
    for i, orden in enumerate(ordenes, 1):
        print(f"  {i}. {PROGRAMAS[orden][1]}")
    eleccion = input(f"\nElige programa [1-{len(ordenes)}]: ").strip()
    if not eleccion.isdigit() or not 1 <= int(eleccion) <= len(ordenes):
        print("Opción no válida.")
        return 1
    orden = ordenes[int(eleccion) - 1]
    argumentos = []
    prefijo = PROGRAMAS[orden][2]
    if prefijo:
        argumentos = elegir_configuracion(prefijo)
        if not argumentos:
            return 1
    elif orden == "falso":
        if input("¿Brazo quieto en Home hasta recibir órdenes? [S/n] ").strip().lower() not in ("n", "no"):
            argumentos.append("--quieto")
    elif orden == "eco":
        argumentos.append("--ver-datos")
    print()
    return ejecutar(orden, argumentos)


def main() -> int:
    try:
        if len(sys.argv) > 1 and sys.argv[1] in PROGRAMAS:
            return ejecutar(sys.argv[1], sys.argv[2:])
        return menu()
    except KeyboardInterrupt:
        print()
        return 130
    except SystemExit as e:                 # los programas salen con SystemExit en algunos errores
        if e.code not in (None, 0) and not isinstance(e.code, int):
            print(e.code)
        return e.code if isinstance(e.code, int) else 1


if __name__ == "__main__":
    con_doble_clic = len(sys.argv) <= 1          # sin argumentos = abierto con doble clic
    codigo = main()
    if getattr(sys, "frozen", False) and con_doble_clic:
        input("\nPulsa Enter para cerrar esta ventana...")   # con doble clic, que no se cierre sin leerla
    sys.exit(codigo)
