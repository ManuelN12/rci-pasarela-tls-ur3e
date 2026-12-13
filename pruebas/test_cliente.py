#!/usr/bin/env python3
"""
Pruebas automáticas del cliente seguro: requisitos C1–C10.

Montan, con una PKI temporal (la misma de test_pasarela.py), el robot falso de la práctica de
TCP/IP, la pasarela y el cliente, y comprueban que:
  - el cliente da los mismos resultados directo y a través de la pasarela (C6, C7);
  - cada situación de error produce un mensaje distinto (C8), y el rechazo del certificado del
    cliente aparece en la primera lectura, no al conectar (C9);
  - se miden los tiempos por fases (C10).

Uso (desde la carpeta del repositorio):
    python3 -m unittest -v pruebas.test_cliente
"""
import logging
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "cliente"))
import cliente_seguro as cli                      # noqa: E402
import pasarela as pas                            # noqa: E402
import ur_protocolo as ur                         # noqa: E402
from pruebas.test_pasarela import CLAVE, crear_pki  # noqa: E402
from transporte import TransporteTCP, TransporteTLS  # noqa: E402
from ur_conexion import ConexionUR                # noqa: E402


def puerto_libre(ip="127.0.0.1") -> int:
    s = socket.create_server((ip, 0))
    p = s.getsockname()[1]
    s.close()
    return p


def esperar_puerto(puerto, limite=5.0):
    fin = time.monotonic() + limite
    while time.monotonic() < fin:
        try:
            socket.create_connection(("127.0.0.1", puerto), timeout=0.2).close()
            return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError(f"nadie escucha en {puerto}")


class PruebasCliente(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("openssl"):
            raise unittest.SkipTest("hace falta la orden openssl")
        cls.dir = Path(tempfile.mkdtemp(prefix="pki-cliente-"))
        crear_pki(cls.dir)
        # Robot falso (sin cambios, de la práctica de TCP/IP), quieto en Home
        cls.puerto_robot = puerto_libre()
        cls.robot = subprocess.Popen(
            [sys.executable, str(RAIZ / "herramientas" / "robot_falso.py"), "--quieto",
             "--puerto-primaria", str(cls.puerto_robot), "--puerto-tiempo-real", str(puerto_libre())],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        esperar_puerto(cls.puerto_robot)
        cls.pasarelas = []
        cls.principal = cls.lanzar_pasarela("127.0.0.1", cls.puerto_robot)

    @classmethod
    def lanzar_pasarela(cls, ip, destino, certificado="pasarela", autorizados=("cliente-a",)):
        config = pas.Configuracion(
            escucha_ip=ip, escucha_puerto=0, destino_ip="127.0.0.1", destino_puerto=destino,
            ca=cls.dir / "ca.crt", certificado=cls.dir / f"{certificado}.crt",
            clave=cls.dir / f"{certificado}.key", autorizados=list(autorizados),
            handshake_s=2, conexion_destino_s=1, registro=cls.dir / f"pasarela{len(cls.pasarelas)}.log")
        p = pas.Pasarela(config, pas.crear_contexto(config, CLAVE),
                         pas.crear_registro(config.registro, en_pantalla=False))
        direccion = p.escuchar()
        threading.Thread(target=p.servir, daemon=True).start()
        cls.pasarelas.append(p)
        return direccion

    @classmethod
    def tearDownClass(cls):
        for p in cls.pasarelas:
            p.detener(espera_s=2)
        cls.robot.terminate()
        cls.robot.wait(5)
        for h in logging.getLogger("pasarela").handlers:
            h.close()
        shutil.rmtree(cls.dir, ignore_errors=True)

    # -- utilidades -----------------------------------------------------------
    def tls(self, cert="cliente-a", ca="ca") -> TransporteTLS:
        return TransporteTLS(self.dir / f"{ca}.crt", self.dir / f"{cert}.crt", self.dir / f"{cert}.key", CLAVE)

    def primer_estado(self, transporte, direccion) -> list:
        """Conecta, lee hasta el primer mensaje de estado y devuelve q_actual (mismo código para TCP y TLS)."""
        con = ConexionUR("prueba", direccion[0], direccion[1], tam_cabecera=ur.CABECERA_PRIMARIA.size,
                         timeout_conexion=2, espera_reintento=0.1, transporte=transporte, registro=lambda *a: None)
        fin = time.monotonic() + 5
        try:
            while time.monotonic() < fin:
                for msg in con.leer():
                    if ur.tipo_mensaje(msg) == ur.MENSAJE_ESTADO_ROBOT:
                        q = ur.decodificar_estado(msg).q_actual
                        if q:
                            return q
        finally:
            con.cerrar()
        self.fail("no llegó ningún estado del robot")

    def error_al_conectar(self, transporte, direccion) -> str:
        with self.assertRaises(OSError) as e:
            transporte.conectar(direccion[0], direccion[1], 1.0)
        return transporte.describir_error(e.exception, direccion[0], direccion[1])

    # -- C1 · C2 · C4 ---------------------------------------------------------
    def test_C01_contrasena_incorrecta_no_carga_la_clave(self):
        with self.assertRaises(ssl.SSLError):
            TransporteTLS(self.dir / "ca.crt", self.dir / "cliente-a.crt", self.dir / "cliente-a.key", "mala")

    def test_C02_C04_solo_tls13_y_presenta_certificado(self):
        t = self.tls()
        self.assertEqual(t.contexto.minimum_version, ssl.TLSVersion.TLSv1_3)
        sock = t.conectar(*self.principal, 2)
        try:
            self.assertEqual(sock.version(), "TLSv1.3")
        finally:
            t.cerrar(sock)

    # -- C5 ------------------------------------------------------------------
    def test_C05_muestra_version_suite_sujeto_y_caducidad(self):
        t = self.tls()
        sock = t.conectar(*self.principal, 2)
        try:
            texto = t.describir_conexion(sock)
        finally:
            t.cerrar(sock)
        for esperado in ("TLSv1.3", "TLS_", "commonName=pasarela-ur3e", "caduca el", "SAN: 127.0.0.1"):
            self.assertIn(esperado, texto)

    # -- C6 · C7 -------------------------------------------------------------
    def test_C06_C07_mismos_resultados_directo_y_por_la_pasarela(self):
        q_directo = self.primer_estado(TransporteTCP(), ("127.0.0.1", self.puerto_robot))
        q_pasarela = self.primer_estado(self.tls(), self.principal)
        self.assertEqual(q_directo, q_pasarela)

    def test_C06_ordenes_por_la_pasarela_mueven_el_robot(self):
        objetivo = [0.4, -1.3, 0.2, -1.5, 0.1, 0.0]
        con = ConexionUR("prueba", *self.principal, tam_cabecera=ur.CABECERA_PRIMARIA.size,
                         transporte=self.tls(), registro=lambda *a: None)
        self.assertTrue(con.enviar_orden(f"movej({objetivo}, a=3, v=3)"))
        fin = time.monotonic() + 8
        while time.monotonic() < fin:
            q = self.primer_estado(TransporteTCP(), ("127.0.0.1", self.puerto_robot))
            if all(abs(a - b) < 1e-3 for a, b in zip(q, objetivo)):
                break
            time.sleep(0.3)
        else:
            self.fail(f"el robot no llegó al objetivo (está en {q})")
        con.enviar_orden(f"movej({cli.POSTURA_HOME}, a=3, v=3)")   # dejarlo en Home para las demás pruebas
        time.sleep(3)

    # -- C8: cinco situaciones con mensajes distintos --------------------------
    def test_C08a_pasarela_inalcanzable(self):
        # Lo que devuelve el sistema cuando la IP no contesta (tiempo agotado) o no hay ruta.
        # Se prueba con los errores concretos: provocarlos de verdad depende de la red del equipo.
        t = self.tls()
        self.assertIn("NO RESPONDE", t.describir_error(socket.timeout("timed out"), "10.172.21.30", 3000))
        sin_ruta = OSError(113, "No route to host")
        self.assertIn("INALCANZABLE", t.describir_error(sin_ruta, "10.172.21.30", 3000))

    def test_C08b_conexion_rechazada(self):
        msg = self.error_al_conectar(self.tls(), ("127.0.0.1", puerto_libre()))
        self.assertIn("CONEXIÓN RECHAZADA", msg)

    def test_C08c_certificado_de_la_pasarela_no_valido_con_motivo(self):
        # 1) CA que no es la del laboratorio
        msg = self.error_al_conectar(self.tls(ca="otra"), self.principal)
        self.assertIn("CERTIFICADO DE LA PASARELA NO VÁLIDO", msg)
        self.assertIn("CA del laboratorio", msg)
        # 2) La IP no está en la SAN: pasarela con el mismo certificado escuchando en 127.0.0.2
        otra_ip = self.lanzar_pasarela("127.0.0.2", self.puerto_robot)
        msg = self.error_al_conectar(self.tls(), otra_ip)
        self.assertIn("no está en la SAN", msg)
        # 3) Certificado de servidor sin serverAuth (la "pasarela" usa un certificado de cliente)
        sin_server_auth = self.lanzar_pasarela("127.0.0.1", self.puerto_robot, certificado="cliente-b")
        msg = self.error_al_conectar(self.tls(), sin_server_auth)
        self.assertIn("CERTIFICADO DE LA PASARELA NO VÁLIDO", msg)

    def test_C08d_C09_certificado_del_cliente_rechazado_en_la_primera_lectura(self):
        t = self.tls(cert="cliente-otra-ca")
        sock = t.conectar(*self.principal, 2)           # C9: conectar NO falla...
        try:
            sock.settimeout(3)
            with self.assertRaises(ssl.SSLError) as e:  # ...el rechazo llega al leer
                sock.recv(100)
        finally:
            t.cerrar(sock)
        msg = t.describir_error(e.exception, *self.principal)
        self.assertIn("LA PASARELA HA RECHAZADO TU CERTIFICADO", msg)

    def test_C08e_cerrada_tras_el_handshake_cliente_no_autorizado(self):
        t = self.tls(cert="cliente-b")
        sock = t.conectar(*self.principal, 2)           # handshake correcto
        try:
            sock.settimeout(3)
            self.assertEqual(sock.recv(100), b"")       # y cierre sin enviar nada del robot
        finally:
            t.cerrar(sock)
        self.assertIn("DESPUÉS DEL HANDSHAKE", t.describir_cierre(sin_datos=True))

    def test_C08e_cerrada_tras_el_handshake_robot_no_disponible(self):
        sin_robot = self.lanzar_pasarela("127.0.0.1", puerto_libre())   # destino sin nadie escuchando
        t = self.tls()
        sock = t.conectar(*sin_robot, 2)
        try:
            sock.settimeout(3)
            self.assertEqual(sock.recv(100), b"")
        finally:
            t.cerrar(sock)

    def test_C08_los_cinco_mensajes_son_distintos(self):
        t = self.tls()
        mensajes = {
            "inalcanzable": t.describir_error(TimeoutError(), "10.0.0.1", 3000),
            "rechazada": t.describir_error(ConnectionRefusedError(), "10.0.0.1", 3000),
            "cert. pasarela": self.error_al_conectar(self.tls(ca="otra"), self.principal),
            "cert. cliente": t.describir_error(_ssl_error("TLSV13_ALERT_CERTIFICATE_REQUIRED"), "10.0.0.1", 3000),
            "cerrada tras handshake": t.describir_cierre(sin_datos=True),
        }
        self.assertEqual(len(set(mensajes.values())), 5, mensajes)

    def test_C08_tls_contra_un_puerto_sin_tls(self):
        msg = self.error_al_conectar(self.tls(), ("127.0.0.1", self.puerto_robot))  # el robot habla TCP en claro
        self.assertIn("NO HAY UN SERVIDOR TLS", msg)

    # -- C10 -----------------------------------------------------------------
    def test_C10_tiempos_por_fases(self):
        cfg = {"robot": ("127.0.0.1", self.puerto_robot), "pasarela": self.principal, "timeout_conexion": 2}
        directo = cli.Destino(cfg, True)
        pasarela = cli.Destino(cfg, False, self.tls())
        r_directo = cli.una_peticion(directo)
        r_pasarela = cli.una_peticion(pasarela)
        self.assertEqual(r_directo["tls_ms"], 0.0)
        self.assertGreater(r_pasarela["tls_ms"], 0.0)
        for r in (r_directo, r_pasarela):
            self.assertGreater(r["total_ms"], 0.0)
            self.assertGreaterEqual(r["total_ms"], r["tcp_ms"] + r["tls_ms"])


def _ssl_error(razon: str) -> ssl.SSLError:
    e = ssl.SSLError(1, razon)
    e.reason = razon
    return e


if __name__ == "__main__":
    unittest.main(verbosity=2)
