"""Transportes intercambiables para el cliente del UR3e: TCP directo o TLS a través de la pasarela.

ConexionUR (ur_conexion.py) no abre sockets por su cuenta: se los pide a un transporte.
Así el código que construye e interpreta los mensajes del robot es el mismo con los dos
(requisito C6); solo cambia por dónde viajan los bytes.

    TransporteTCP  -> socket TCP normal, directo al robot (C7: para comparar)
    TransporteTLS  -> TLS 1.3 con autenticación mutua hacia la pasarela (C1–C5)

Los dos tienen la misma interfaz:
    conectar(ip, puerto, timeout) -> socket     abre la conexión (y hace el handshake si es TLS)
    cerrar(sock)                                cierra (con close_notify si es TLS)
    describir_conexion(sock)    -> str          qué se ha negociado (C5)
    describir_error(exc, ...)   -> str          mensaje claro para el usuario (C8, C9)
    describir_cierre(sin_datos) -> str          qué significa que el otro extremo cierre (C8)
    es_fatal(exc)               -> bool         si reintentar no va a servir de nada
    tiempos                                     duración de la última conexión por fases (C10)
"""
from __future__ import annotations

import socket
import ssl
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional


# ---------------------------------------------------------------------------
# Errores de red comunes a los dos transportes (C8: inalcanzable / rechazada)
# ---------------------------------------------------------------------------
def _error_red(exc: OSError, quien: str, ip: str, puerto: int) -> Optional[str]:
    if isinstance(exc, ConnectionRefusedError):
        pregunta = "¿Está arrancada la pasarela?" if quien == "la pasarela" else "¿Está encendido el robot?"
        return f"CONEXIÓN RECHAZADA: en {ip}:{puerto} no escucha nadie. {pregunta} ¿Es el puerto correcto?"
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return (f"{quien.upper()} NO RESPONDE: {ip}:{puerto} no contesta (tiempo agotado). "
                "¿IP correcta? ¿Estás en la misma red? ¿Hay un cortafuegos?")
    if isinstance(exc, OSError) and exc.errno in (101, 113, 10051, 10065):  # red / equipo inalcanzable
        return (f"{quien.upper()} INALCANZABLE: no hay ruta hasta {ip} ({exc.strerror}). "
                "Revisa la IP y la red (cable, Wi-Fi filtrada, VLAN).")
    if isinstance(exc, socket.gaierror):
        return f"DIRECCIÓN NO VÁLIDA: no se puede resolver '{ip}'."
    return None


class TransporteTCP:
    """Conexión TCP directa al robot, sin cifrar (C7)."""
    nombre = "TCP directo (sin cifrar)"

    def __init__(self) -> None:
        self.tiempos: Dict[str, float] = {}

    def conectar(self, ip: str, puerto: int, timeout: float) -> socket.socket:
        t0 = time.perf_counter()
        sock = socket.create_connection((ip, puerto), timeout=timeout)
        self.tiempos = {"tcp_ms": (time.perf_counter() - t0) * 1000, "tls_ms": 0.0}
        return sock

    def cerrar(self, sock: socket.socket) -> None:
        try:
            sock.close()
        except OSError:
            pass

    def describir_conexion(self, sock: socket.socket) -> str:
        return "TCP sin cifrar: cualquiera en la red puede leer y modificar los datos"

    def describir_error(self, exc: BaseException, ip: str, puerto: int) -> str:
        return _error_red(exc, "el robot", ip, puerto) or f"error de red ({exc})"

    def describir_cierre(self, sin_datos: bool) -> str:
        return "el robot ha cerrado la conexión"

    def es_fatal(self, exc: BaseException) -> bool:
        return False


# ---------------------------------------------------------------------------
class TransporteTLS:
    """TLS 1.3 con autenticación mutua hacia la pasarela."""
    nombre = "TLS 1.3 a través de la pasarela"

    def __init__(self, ca: Path, certificado: Optional[Path], clave: Optional[Path],
                 contrasena: Optional[str]) -> None:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)  # lado cliente: valida al servidor por defecto
        ctx.minimum_version = ssl.TLSVersion.TLSv1_3    # C4: solo TLS 1.3
        # C3: SOLO la CA del laboratorio (no las del sistema). PROTOCOL_TLS_CLIENT ya activa
        # verify_mode = CERT_REQUIRED, check_hostname = True y la comprobación del uso serverAuth.
        ctx.load_verify_locations(cafile=str(ca))
        # C2: el certificado del cliente que se presentará en el handshake (clave cifrada, C1).
        # Sin certificado solo para la prueba de la demostración: la pasarela debe rechazarlo.
        if certificado is not None:
            ctx.load_cert_chain(str(certificado), str(clave), password=contrasena)
        self.sin_certificado = certificado is None
        self.contexto = ctx
        self.tiempos: Dict[str, float] = {}

    def conectar(self, ip: str, puerto: int, timeout: float) -> ssl.SSLSocket:
        t0 = time.perf_counter()
        sock = socket.create_connection((ip, puerto), timeout=timeout)
        t1 = time.perf_counter()
        try:
            # server_hostname = la IP de la pasarela: así se comprueba que esa IP está en la SAN (C3)
            tls = self.contexto.wrap_socket(sock, server_hostname=ip,
                                            suppress_ragged_eofs=False)
        except BaseException:
            sock.close()
            raise
        t2 = time.perf_counter()
        self.tiempos = {"tcp_ms": (t1 - t0) * 1000, "tls_ms": (t2 - t1) * 1000}
        return tls

    def cerrar(self, sock: ssl.SSLSocket) -> None:
        """Cierre ordenado: close_notify (unwrap) y después cerrar el TCP."""
        try:
            sock.settimeout(0.5)
            sock.unwrap()
        except (ssl.SSLError, OSError, ValueError):
            pass               # la pasarela ya cerró: no hay a quién avisar
        try:
            sock.close()
        except OSError:
            pass

    def describir_conexion(self, sock: ssl.SSLSocket) -> str:
        """C5: versión, suite, sujeto y caducidad del certificado de la pasarela."""
        cert = sock.getpeercert() or {}
        sujeto = ", ".join(f"{k}={v}" for rdn in cert.get("subject", ()) for k, v in rdn)
        emisor = ", ".join(f"{k}={v}" for rdn in cert.get("issuer", ()) for k, v in rdn)
        caduca_txt = cert.get("notAfter", "?")
        try:
            caduca = datetime.fromtimestamp(ssl.cert_time_to_seconds(caduca_txt), timezone.utc)
            dias = (caduca - datetime.now(timezone.utc)).days
            caduca_txt = f"{caduca:%d/%m/%Y %H:%M} UTC (quedan {dias} días)"
        except (ValueError, TypeError):
            pass
        san = ", ".join(v for _, v in cert.get("subjectAltName", ()))
        suite, _, bits = sock.cipher()
        return (f"{sock.version()} · suite {suite} ({bits} bits)\n"
                f"    certificado de la pasarela: {sujeto} · emitido por {emisor}\n"
                f"    SAN: {san} · caduca el {caduca_txt}")

    def describir_error(self, exc: BaseException, ip: str, puerto: int) -> str:
        red = _error_red(exc, "la pasarela", ip, puerto)
        if red:
            return red
        if isinstance(exc, ssl.SSLCertVerificationError):
            # Lo detecta ESTE cliente al validar el certificado de la pasarela (C3)
            motivos = {
                "IP address mismatch": f"la IP {ip} no está en la SAN del certificado: "
                                       "¿te has conectado a otro equipo, o el certificado es de otra IP?",
                "unable to get local issuer certificate": "no lo ha firmado la CA del laboratorio",
                "self-signed certificate in certificate chain": "su CA raíz no es la CA del laboratorio",
                "self signed certificate in certificate chain": "su CA raíz no es la CA del laboratorio",
                "certificate has expired": "está caducado",
                "certificate is not yet valid": "todavía no es válido (¿hora del equipo mal?)",
                "unsuitable certificate purpose": "no está emitido para servidores (falta serverAuth)",
                "unsupported certificate purpose": "no está emitido para servidores (falta serverAuth)",
            }
            # Según la versión, el mensaje lleva detalles detrás ("IP address mismatch, certificate is
            # not valid for '10.172.21.31'"): se busca por el principio.
            detalle = exc.verify_message or str(exc)
            motivo = next((m for clave, m in motivos.items() if detalle.startswith(clave)), detalle)
            return f"CERTIFICADO DE LA PASARELA NO VÁLIDO: {motivo}. Conexión abortada (posible suplantación)."
        if isinstance(exc, ssl.SSLError):
            razon = exc.reason or ""
            # Lo decide la PASARELA sobre el certificado de este cliente. En TLS 1.3 llega
            # en la primera lectura, después de un handshake que aquí parecía correcto (C9).
            rechazos = {
                "TLSV13_ALERT_CERTIFICATE_REQUIRED": "no has presentado certificado",
                "TLSV1_ALERT_UNKNOWN_CA": "tu certificado no lo ha firmado la CA del laboratorio",
                "SSLV3_ALERT_BAD_CERTIFICATE": "tu certificado no es válido",
                "SSLV3_ALERT_UNSUPPORTED_CERTIFICATE": "tu certificado no está emitido para clientes "
                                                       "(falta clientAuth)",
                "SSLV3_ALERT_CERTIFICATE_EXPIRED": "tu certificado está caducado",
                "SSLV3_ALERT_CERTIFICATE_REVOKED": "tu certificado está revocado",
            }
            if razon in rechazos:
                return f"LA PASARELA HA RECHAZADO TU CERTIFICADO: {rechazos[razon]}."
            if razon in ("TLSV1_ALERT_PROTOCOL_VERSION", "UNSUPPORTED_PROTOCOL", "NO_PROTOCOLS_AVAILABLE"):
                return "VERSIÓN DE TLS NO ADMITIDA: la pasarela y el cliente no coinciden en TLS 1.3."
            if razon in ("WRONG_VERSION_NUMBER", "RECORD_LAYER_FAILURE", "PACKET_LENGTH_TOO_LONG"):
                return (f"EN {ip}:{puerto} NO HAY UN SERVIDOR TLS: ¿es el puerto del robot (sin TLS) "
                        "en vez del de la pasarela? Para ir directo al robot usa --directo.")
            if isinstance(exc, ssl.SSLEOFError):
                return "la pasarela cortó la conexión TLS sin close_notify"
            return f"error TLS: {razon or exc}"
        if isinstance(exc, ConnectionResetError):
            return "la pasarela reinició la conexión (RST)"
        return f"error de red ({exc})"

    def describir_cierre(self, sin_datos: bool) -> str:
        if sin_datos:
            # Handshake correcto pero la pasarela cierra sin enviar nada del robot (C8)
            return ("LA PASARELA CERRÓ LA CONEXIÓN DESPUÉS DEL HANDSHAKE: o tu certificado (CN) no "
                    "está autorizado, o la pasarela no ha podido conectar con el robot. "
                    "El motivo exacto está en el registro de la pasarela.")
        return "la pasarela cerró la conexión (el robot se ha desconectado o la pasarela se ha detenido)"

    def es_fatal(self, exc: BaseException) -> bool:
        """Errores de certificados o de versión: reintentar no los arregla."""
        return isinstance(exc, ssl.SSLError) and not isinstance(exc, ssl.SSLEOFError)
