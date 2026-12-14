#!/usr/bin/env python3
"""
Pasarela TLS para el UR3e
=========================

Servidor TLS 1.3 hacia los clientes y cliente TCP hacia el robot (o hacia el
servidor de eco en las pruebas). Exige certificado a cada cliente, comprueba que
su CN está autorizado y, desde ese momento, copia bytes en los dos sentidos sin
interpretarlos.

Uso:
    python3 pasarela.py                             (usa config/pasarela.json)
    python3 pasarela.py --config config/pasarela.casa.json

La contraseña de la clave privada se pide al arrancar (no se ve al teclearla) o
se lee de la variable de entorno PASARELA_CLAVE. Nunca está en la configuración.

Diseño (docs/E2_diseno_pasarela.md):
    hilo principal  -> solo acepta conexiones y lanza un hilo de sesión por cliente
    hilo de sesión  -> handshake, autorización, conexión con el destino,
                       copia cliente -> destino y, al final, cierra todo
    hilo de vuelta  -> copia destino -> cliente

Solo usa la biblioteca estándar de Python (3.8 o posterior).
"""
from __future__ import annotations

import argparse
import getpass
import itertools
import json
import logging
import os
import select
import signal
import socket
import ssl
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

# Carpeta del programa: la del .py, o la del .exe si va empaquetado con PyInstaller
# (config/ y registros/ van junto al .exe, para poder cambiar IP sin reconstruirlo).
if getattr(sys, "frozen", False):
    CARPETA = Path(sys.executable).resolve().parent
else:
    CARPETA = Path(__file__).resolve().parent

# Tamaño máximo de cada lectura. Es solo un tope: recv devuelve lo que haya
# llegado (1 byte o 64 KiB), y lo que llega se reenvía tal cual (P12).
TAM_LECTURA = 65536

# Cada cuánto despiertan los hilos bloqueados en accept/recv para comprobar si
# deben terminar. No retrasa los datos: si llegan bytes, recv vuelve en el acto.
ESPERA_COMPROBACION_S = 0.5

# Tiempo máximo esperando el close_notify del otro extremo al cerrar.
ESPERA_CIERRE_TLS_S = 1.0

# Si un extremo no acepta datos durante este tiempo (no lee), se cierra la sesión.
ESPERA_ESCRITURA_S = 10.0


# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------
@dataclass
class Configuracion:
    escucha_ip: str
    escucha_puerto: int
    destino_ip: str
    destino_puerto: int
    ca: Path
    certificado: Path
    clave: Path
    autorizados: list = field(default_factory=list)
    handshake_s: float = 10.0
    conexion_destino_s: float = 5.0
    # Si el destino pasa este tiempo sin enviar nada, se da por caído (0 = no vigilar).
    # El UR3e envía su estado a 10 Hz: un silencio de 1,5 s significa cable cortado o robot colgado,
    # casos en los que no llega ni FIN ni RST. Con el servidor de eco debe ser 0 (solo responde).
    silencio_destino_s: float = 0.0
    max_clientes: int = 8
    registro: Path = CARPETA / "registros" / "pasarela.log"


def _ruta(valor: str) -> Path:
    """'~' es la carpeta personal; una ruta relativa se toma desde la carpeta del programa."""
    p = Path(os.path.expanduser(valor))
    return p if p.is_absolute() else (CARPETA / p).resolve()


def cargar_configuracion(fichero: Path) -> Configuracion:
    with open(fichero, encoding="utf-8") as f:
        d = json.load(f)
    c = Configuracion(
        escucha_ip=d["escucha"]["ip"],
        escucha_puerto=int(d["escucha"]["puerto"]),
        destino_ip=d["destino"]["ip"],
        destino_puerto=int(d["destino"]["puerto"]),
        ca=_ruta(d["tls"]["ca"]),
        certificado=_ruta(d["tls"]["certificado"]),
        clave=_ruta(d["tls"]["clave"]),
        autorizados=list(d.get("autorizados", [])),
        handshake_s=float(d.get("tiempos", {}).get("handshake_s", 10)),
        conexion_destino_s=float(d.get("tiempos", {}).get("conexion_destino_s", 5)),
        silencio_destino_s=float(d.get("tiempos", {}).get("silencio_destino_s", 0)),
        max_clientes=int(d.get("max_clientes", 8)),
        registro=_ruta(d.get("registro", "registros/pasarela.log")),
    )
    # P1: escuchar solo en la IP de la pasarela, nunca en todas las direcciones.
    if c.escucha_ip in ("", "0.0.0.0", "::"):
        raise ValueError(
            f"escucha.ip = '{c.escucha_ip}' abriría el puerto en TODAS las interfaces del equipo. "
            "Pon la IP de la pasarela en la red del laboratorio (requisito P1)."
        )
    for nombre in ("ca", "certificado", "clave"):
        if not getattr(c, nombre).is_file():
            raise FileNotFoundError(f"tls.{nombre}: no existe el fichero {getattr(c, nombre)}")
    return c


# ---------------------------------------------------------------------------
# Registro (fichero + pantalla). logging es seguro con varios hilos.
# ---------------------------------------------------------------------------
def crear_registro(fichero: Path, en_pantalla: bool = True) -> logging.Logger:
    fichero.parent.mkdir(parents=True, exist_ok=True)
    reg = logging.getLogger("pasarela")
    reg.setLevel(logging.INFO)
    for viejo in reg.handlers:          # si se crea dos veces (pruebas), cerrar los ficheros anteriores
        viejo.close()
    reg.handlers.clear()
    formato = logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S")
    manejadores = [logging.FileHandler(fichero, encoding="utf-8")]
    if en_pantalla:
        manejadores.append(logging.StreamHandler(sys.stdout))
    for m in manejadores:
        m.setFormatter(formato)
        reg.addHandler(m)
    reg.propagate = False
    return reg


# ---------------------------------------------------------------------------
# Contexto TLS de la pasarela
# ---------------------------------------------------------------------------
def crear_contexto(c: Configuracion, contrasena: str) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)          # lado servidor
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3           # P3: nada anterior a TLS 1.3
    ctx.load_cert_chain(c.certificado, c.clave, password=contrasena)  # P2: clave cifrada
    # P5: SOLO la CA del laboratorio. No se usa create_default_context ni
    # load_default_certs, que añadirían las CA del sistema operativo.
    ctx.load_verify_locations(cafile=str(c.ca))
    ctx.verify_mode = ssl.CERT_REQUIRED                    # P4: certificado obligatorio
    # P6: OpenSSL comprueba en el lado servidor que el certificado del cliente
    # permite el uso clientAuth; uno emitido solo con serverAuth se rechaza.
    return ctx


def pedir_contrasena_y_crear_contexto(c: Configuracion, registro: logging.Logger) -> ssl.SSLContext:
    """Pide la contraseña (hasta 3 intentos) o la toma de PASARELA_CLAVE."""
    desde_entorno = os.environ.get("PASARELA_CLAVE")
    intentos = 1 if desde_entorno is not None else 3
    for i in range(intentos):
        contrasena = desde_entorno if desde_entorno is not None else getpass.getpass(
            f"Contraseña de {c.clave.name}: ")
        try:
            return crear_contexto(c, contrasena)
        except ssl.SSLError as e:
            # Contraseña incorrecta o clave que no corresponde al certificado
            registro.error("No se puede cargar la clave de la pasarela (%s). ¿Contraseña incorrecta? (%d/%d)",
                           e.reason or e, i + 1, intentos)
        finally:
            contrasena = None
    raise SystemExit(2)


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def cn_del_certificado(cert: dict) -> str | None:
    """getpeercert() devuelve el sujeto como tuplas de pares; buscamos commonName."""
    for rdn in cert.get("subject", ()):
        for clave, valor in rdn:
            if clave == "commonName":
                return valor
    return None


def motivo_fallo_handshake(e: BaseException) -> str:
    """Traduce las excepciones del handshake a un motivo legible para el registro."""
    if isinstance(e, (socket.timeout, TimeoutError)):
        return "el cliente no completó el handshake a tiempo"
    if isinstance(e, ssl.SSLCertVerificationError):
        # Error de validación del certificado del CLIENTE hecha por la pasarela
        return f"certificado del cliente no válido: {e.verify_message}"
    if isinstance(e, ssl.SSLEOFError):
        return "el cliente cerró la conexión durante el handshake"
    if isinstance(e, ssl.SSLError):
        traducciones = {
            "PEER_DID_NOT_RETURN_A_CERTIFICATE": "el cliente no presentó certificado",
            "TLSV1_ALERT_UNKNOWN_CA": "el cliente no confía en la CA de la pasarela (alerta unknown_ca)",
            "SSLV3_ALERT_BAD_CERTIFICATE": "el cliente rechazó el certificado de la pasarela "
                                           "(alerta bad_certificate; ¿IP fuera de la SAN?)",
            "UNSUPPORTED_PROTOCOL": "versión de TLS no admitida (solo TLS 1.3)",
            "TLSV1_ALERT_PROTOCOL_VERSION": "versión de TLS no admitida (solo TLS 1.3)",
            "WRONG_VERSION_NUMBER": "lo recibido no es TLS",
            "HTTP_REQUEST": "lo recibido es HTTP, no TLS",
            "UNSUPPORTED_CERTIFICATE_PURPOSE": "el certificado del cliente no permite el uso clientAuth",
        }
        return traducciones.get(e.reason or "", f"error TLS: {e.reason or e}")
    if isinstance(e, ConnectionResetError):
        return "el cliente reinició la conexión (RST) durante el handshake"
    return f"{type(e).__name__}: {e}"


def cerrar_tcp(s: socket.socket | None) -> None:
    if s is None:
        return
    try:
        s.shutdown(socket.SHUT_RDWR)       # FIN al otro extremo
    except OSError:
        pass                               # ya estaba cerrado o cortado
    s.close()


def cerrar_tls(s: ssl.SSLSocket | None, ordenado: bool = True) -> None:
    """Cierre TLS ordenado: unwrap() envía close_notify antes de cerrar el TCP."""
    if s is None:
        return
    if ordenado:
        try:
            s.settimeout(ESPERA_CIERRE_TLS_S)
            s.unwrap()                     # envía close_notify (y espera el del otro, poco)
        except (ssl.SSLError, OSError, ValueError):
            pass                           # el otro extremo ya no está: no hay a quién esperar
    cerrar_tcp(s)


# ---------------------------------------------------------------------------
# Canales: la misma interfaz (recv con espera, sendall) para el lado TLS y el TCP
# ---------------------------------------------------------------------------
class CanalTLS:
    """Socket TLS que pueden usar dos hilos a la vez: uno lee y otro escribe.

    Un objeto TLS de OpenSSL NO admite que dos hilos lo usen al mismo tiempo
    (con OpenSSL 3.0 se corrompen los registros: WRONG_VERSION_NUMBER). Por eso
    cada operación TLS se hace con un cerrojo. Para que el hilo que espera datos
    no bloquee al que escribe, el socket es no bloqueante y la ESPERA se hace
    fuera del cerrojo con select(); dentro solo está la operación TLS en sí,
    que dura microsegundos.
    """

    def __init__(self, tls: ssl.SSLSocket):
        self.tls = tls
        self._cerrojo = threading.Lock()
        tls.setblocking(False)

    def _esperar(self, necesita_escribir: bool, limite: float) -> None:
        resto = limite - time.monotonic()
        if resto <= 0:
            raise socket.timeout("tiempo agotado")
        if necesita_escribir:
            select.select([], [self.tls], [], resto)
        else:
            select.select([self.tls], [], [], resto)

    def recv(self, n: int, espera: float) -> bytes:
        """Devuelve datos, b'' si el otro extremo cerró con close_notify, o socket.timeout."""
        limite = time.monotonic() + espera
        while True:
            with self._cerrojo:
                try:
                    return self.tls.recv(n)
                except ssl.SSLWantReadError:      # aún no hay un registro TLS completo
                    necesita_escribir = False
                except ssl.SSLWantWriteError:     # TLS necesita enviar algo antes de leer
                    necesita_escribir = True
            self._esperar(necesita_escribir, limite)

    def sendall(self, datos: bytes, espera: float = ESPERA_ESCRITURA_S) -> None:
        vista = memoryview(datos)
        limite = time.monotonic() + espera
        while vista:
            with self._cerrojo:
                try:
                    enviados = self.tls.send(vista)
                    vista = vista[enviados:]
                    continue
                except ssl.SSLWantWriteError:     # el búfer de envío está lleno
                    necesita_escribir = True
                except ssl.SSLWantReadError:
                    necesita_escribir = False
            self._esperar(necesita_escribir, limite)


class CanalTCP:
    """Socket TCP normal. Leer y escribir a la vez desde dos hilos sí es seguro."""

    def __init__(self, s: socket.socket):
        self.s = s
        s.settimeout(ESPERA_ESCRITURA_S)          # se aplica a sendall

    def recv(self, n: int, espera: float) -> bytes:
        listos, _, _ = select.select([self.s], [], [], espera)
        if not listos:
            raise socket.timeout("tiempo agotado")
        return self.s.recv(n)

    def sendall(self, datos: bytes) -> None:
        self.s.sendall(datos)


# ---------------------------------------------------------------------------
# Una sesión = un cliente
# ---------------------------------------------------------------------------
class Sesion:
    def __init__(self, pasarela: "Pasarela", conexion: socket.socket, direccion, numero: int):
        self.p = pasarela
        self.c = pasarela.config
        self.reg = pasarela.registro
        self.tcp = conexion
        self.etiqueta = f"[#{numero} {direccion[0]}:{direccion[1]}]"
        self.tls: ssl.SSLSocket | None = None
        self.destino: socket.socket | None = None
        self.fin = threading.Event()
        self.motivo: str | None = None
        self.corte_cliente = False         # el cliente desapareció sin close_notify
        self.bytes_a_destino = 0
        self.bytes_a_cliente = 0
        self._cerrojo = threading.Lock()

    # -- el primero que detecta el final deja escrito el motivo
    def terminar(self, motivo: str, corte_cliente: bool = False) -> None:
        with self._cerrojo:
            if self.motivo is None:
                self.motivo = motivo
                self.corte_cliente = corte_cliente
        self.fin.set()

    def debe_parar(self) -> bool:
        return self.fin.is_set() or self.p.parar.is_set()

    def ejecutar(self) -> None:
        try:
            self._ejecutar()
        except Exception:                  # nunca debe tumbar la pasarela
            self.reg.exception("%s error inesperado en la sesión", self.etiqueta)
            if self.tls is not None:
                cerrar_tls(self.tls, ordenado=False)
            else:
                cerrar_tcp(self.tcp)
            cerrar_tcp(self.destino)
        finally:
            self.p.sesion_terminada(self)

    def _ejecutar(self) -> None:
        # 1) Handshake con tiempo límite (P8). Se hace en este hilo, no en el
        #    principal: un cliente que no habla solo bloquea su propia sesión (P10).
        self.tcp.settimeout(self.c.handshake_s)
        try:
            self.tls = self.p.contexto.wrap_socket(
                self.tcp, server_side=True,
                suppress_ragged_eofs=False)  # para distinguir un corte de un cierre ordenado
        except (ssl.SSLError, OSError) as e:
            self.reg.warning("%s handshake fallido: %s", self.etiqueta, motivo_fallo_handshake(e))
            cerrar_tcp(self.tcp)            # no hay sesión TLS: solo se cierra el TCP
            return

        version = self.tls.version()
        suite = self.tls.cipher()[0]
        cn = cn_del_certificado(self.tls.getpeercert() or {})
        datos_tls = f"CN={cn} · {version} · {suite}"

        # 2) Autorización por CN (P7). Si no está en la lista: cierre sin tocar el destino.
        if cn not in self.c.autorizados:
            self.reg.warning("%s rechazado: CN no autorizado · %s", self.etiqueta, datos_tls)
            cerrar_tls(self.tls)
            return
        self.reg.info("%s handshake OK · %s", self.etiqueta, datos_tls)

        # 3) Conexión TCP con el destino (P11). Si falla: registro y cierre TLS ordenado (P13).
        destino_txt = f"{self.c.destino_ip}:{self.c.destino_puerto}"
        try:
            self.destino = socket.create_connection(
                (self.c.destino_ip, self.c.destino_puerto), timeout=self.c.conexion_destino_s)
        except OSError as e:
            self.reg.error("%s no se puede conectar con el destino %s: %s · se cierra el cliente",
                           self.etiqueta, destino_txt, e.strerror or e)
            cerrar_tls(self.tls)
            return
        self.reg.info("%s conectado con el destino %s", self.etiqueta, destino_txt)

        # Sin el algoritmo de Nagle: las órdenes pequeñas salen sin esperar a juntar más datos.
        for s in (self.tls, self.destino):
            try:
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass

        # 4) Reenvío en los dos sentidos (P12): un hilo de vuelta y este mismo hilo de ida.
        self.canal_cliente = CanalTLS(self.tls)
        self.canal_destino = CanalTCP(self.destino)
        inicio = time.monotonic()
        vuelta = threading.Thread(target=self._copiar_destino_a_cliente,
                                  name=f"vuelta-{self.etiqueta}", daemon=True)
        vuelta.start()
        self._copiar_cliente_a_destino()
        vuelta.join()

        # 5) Cierre (P14). Solo este hilo cierra, y cuando ya no queda nadie copiando.
        cerrar_tcp(self.destino)
        cerrar_tls(self.tls, ordenado=not self.corte_cliente)
        duracion = time.monotonic() - inicio
        self.reg.info("%s cerrada: %s · %d B cliente→destino · %d B destino→cliente · %.1f s",
                      self.etiqueta, self.motivo, self.bytes_a_destino, self.bytes_a_cliente, duracion)

    # -- copia en un sentido. La usan los dos hilos con los papeles cambiados.
    def _copiar(self, origen, destino, desde_cliente: bool) -> None:
        nombre_origen, nombre_destino = ("el cliente", "el destino") if desde_cliente else ("el destino", "el cliente")
        silencio_max = 0.0 if desde_cliente else self.c.silencio_destino_s
        ultimo_dato = time.monotonic()
        try:
            while not self.debe_parar():
                # --- leer del origen
                try:
                    datos = origen.recv(TAM_LECTURA, ESPERA_COMPROBACION_S)
                except socket.timeout:
                    # No ha llegado nada: comprobar si hay que parar (bucle) y, en el sentido
                    # destino→cliente, si el destino lleva demasiado callado (cable cortado).
                    if silencio_max and time.monotonic() - ultimo_dato > silencio_max:
                        self.terminar(f"el destino no envía datos desde hace {silencio_max:g} s "
                                      "(¿cable desconectado o robot colgado?)")
                        return
                    continue
                except ssl.SSLEOFError:     # TCP cerrado sin close_notify (proceso matado, cable...)
                    self.terminar("el cliente cortó la conexión sin close_notify", corte_cliente=True)
                    return
                except OSError as e:        # RST, error TLS...
                    self.terminar(f"error al leer de {nombre_origen}: {_describir(e)}",
                                  corte_cliente=desde_cliente)
                    return
                ultimo_dato = time.monotonic()
                if not datos:               # P15: 0 bytes = cierre ordenado del origen
                    self.terminar("cerrada por el cliente" if desde_cliente else "el destino cerró la conexión")
                    return
                # --- escribir en el otro lado, tal cual (P12)
                try:
                    destino.sendall(datos)
                except socket.timeout:
                    self.terminar(f"{nombre_destino} no lee los datos (bloqueado)",
                                  corte_cliente=not desde_cliente)
                    return
                except OSError as e:
                    self.terminar(f"error al escribir en {nombre_destino}: {_describir(e)}",
                                  corte_cliente=not desde_cliente)
                    return
                if desde_cliente:
                    self.bytes_a_destino += len(datos)
                else:
                    self.bytes_a_cliente += len(datos)
            if self.p.parar.is_set():
                self.terminar("pasarela detenida")
        finally:
            self.fin.set()                  # avisa al otro sentido

    def _copiar_cliente_a_destino(self) -> None:
        self._copiar(self.canal_cliente, self.canal_destino, desde_cliente=True)

    def _copiar_destino_a_cliente(self) -> None:
        self._copiar(self.canal_destino, self.canal_cliente, desde_cliente=False)


def _describir(e: OSError) -> str:
    if isinstance(e, ssl.SSLError):
        return e.reason or str(e)
    return f"{type(e).__name__}" + (f" ({e.strerror})" if e.strerror else "")


# ---------------------------------------------------------------------------
# La pasarela: escucha, acepta y lanza sesiones
# ---------------------------------------------------------------------------
class Pasarela:
    def __init__(self, config: Configuracion, contexto: ssl.SSLContext, registro: logging.Logger):
        self.config = config
        self.contexto = contexto
        self.registro = registro
        self.parar = threading.Event()
        self._detenida = False
        self.servidor: socket.socket | None = None
        self._huecos = threading.BoundedSemaphore(config.max_clientes)
        self._sesiones: set = set()
        self._hilos: set = set()
        self._cerrojo = threading.Lock()
        self._numeros = itertools.count(1)

    def escuchar(self) -> tuple:
        # P1: create_server enlaza SOLO la IP indicada (no 0.0.0.0).
        self.servidor = socket.create_server((self.config.escucha_ip, self.config.escucha_puerto))
        self.servidor.settimeout(ESPERA_COMPROBACION_S)
        direccion = self.servidor.getsockname()[:2]
        self.registro.info("Pasarela escuchando en %s:%d (TLS 1.3, certificado de cliente obligatorio) "
                           "→ destino %s:%d · autorizados: %s",
                           direccion[0], direccion[1], self.config.destino_ip, self.config.destino_puerto,
                           ", ".join(self.config.autorizados) or "(ninguno)")
        return direccion

    def servir(self) -> None:
        """Bucle del hilo principal. Termina cuando se activa self.parar."""
        while not self.parar.is_set():
            try:
                conexion, direccion = self.servidor.accept()
            except socket.timeout:
                continue                    # despertar periódico para comprobar 'parar'
            except OSError:
                if self.parar.is_set():
                    break
                raise
            if not self._huecos.acquire(blocking=False):
                self.registro.warning("[%s:%d] rechazado: límite de %d clientes simultáneos",
                                      direccion[0], direccion[1], self.config.max_clientes)
                cerrar_tcp(conexion)
                continue
            sesion = Sesion(self, conexion, direccion, next(self._numeros))
            hilo = threading.Thread(target=sesion.ejecutar, name=f"sesion{sesion.etiqueta}", daemon=True)
            with self._cerrojo:
                self._sesiones.add(sesion)
                self._hilos.add(hilo)
            hilo.start()

    def sesion_terminada(self, sesion: Sesion) -> None:
        with self._cerrojo:
            self._sesiones.discard(sesion)
            self._hilos.discard(threading.current_thread())
        self._huecos.release()

    def detener(self, espera_s: float = 5.0) -> None:
        """P16: dejar de aceptar, cerrar las sesiones con close_notify y esperar a los hilos."""
        if self._detenida:
            return
        self._detenida = True
        self.parar.set()                    # las sesiones lo ven en menos de 0,5 s
        if self.servidor is not None:
            self.servidor.close()           # deja de aceptar conexiones
        with self._cerrojo:
            hilos = list(self._hilos)
            abiertas = len(self._sesiones)
        self.registro.info("Deteniendo la pasarela: %d sesión(es) abierta(s)", abiertas)
        limite = time.monotonic() + espera_s
        for h in hilos:
            h.join(max(0.0, limite - time.monotonic()))
        quedan = sum(h.is_alive() for h in hilos)
        if quedan:
            self.registro.warning("%d hilo(s) no terminaron a tiempo", quedan)
        self.registro.info("Pasarela detenida")

    @property
    def sesiones_activas(self) -> int:
        with self._cerrojo:
            return len(self._sesiones)


# ---------------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Pasarela TLS 1.3 → TCP para el UR3e")
    ap.add_argument("--config", default=str(CARPETA / "config" / "pasarela.json"),
                    help="fichero de configuración JSON (por defecto config/pasarela.json)")
    args = ap.parse_args(argv)

    try:
        config = cargar_configuracion(Path(args.config))
    except (OSError, KeyError, ValueError, json.JSONDecodeError) as e:
        print(f"Error en la configuración ({args.config}): {e}", file=sys.stderr)
        return 1

    registro = crear_registro(config.registro)
    contexto = pedir_contrasena_y_crear_contexto(config, registro)
    pasarela = Pasarela(config, contexto, registro)
    try:
        pasarela.escuchar()
    except OSError as e:
        registro.error("No se puede escuchar en %s:%d: %s", config.escucha_ip, config.escucha_puerto,
                       e.strerror or e)
        return 1

    # Ctrl+C (SIGINT) y SIGTERM: parada ordenada
    signal.signal(signal.SIGTERM, lambda *_: pasarela.parar.set())
    print("Pulsa Ctrl+C para detener la pasarela.")
    try:
        pasarela.servir()
    except KeyboardInterrupt:
        pass
    finally:
        pasarela.detener()
    return 0


if __name__ == "__main__":
    sys.exit(main())
