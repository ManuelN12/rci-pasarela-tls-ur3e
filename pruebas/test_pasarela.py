#!/usr/bin/env python3
"""
Pruebas automáticas de la pasarela: una por requisito P1–P16.

Cada ejecución crea una PKI temporal con OpenSSL (CA del laboratorio, pasarela,
cliente-a, cliente-b, un cliente emitido con serverAuth y una "CA de otro
estudiante"), arranca la pasarela y un servidor de eco en 127.0.0.1 con puertos
libres, y prueba cada requisito con clientes TLS escritos en Python.
No usa la PKI de ~/pki ni sus contraseñas.

Uso (desde la carpeta del repositorio):
    python3 -m unittest -v pruebas.test_pasarela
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

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pasarela as pas  # noqa: E402

CLAVE = "prueba-automatica"   # contraseña SOLO de la PKI temporal de las pruebas


# ---------------------------------------------------------------------------
# PKI temporal (las mismas órdenes que en la Fase 1, sin preguntar contraseñas)
# ---------------------------------------------------------------------------
def _openssl(*args, cwd):
    subprocess.run(["openssl", *args], cwd=cwd, check=True, capture_output=True)


def crear_pki(d: Path) -> None:
    pw = ["-passout", f"pass:{CLAVE}"]
    pi = ["-passin", f"pass:{CLAVE}"]
    for ca, cn in (("ca", "CA Robot Lab - pruebas"), ("otra", "CA de otro estudiante")):
        _openssl("req", "-x509", "-newkey", "rsa:2048", "-sha256", "-days", "1", "-keyout", f"{ca}.key",
                 "-out", f"{ca}.crt", "-subj", f"/CN={cn}", "-addext", "basicConstraints=critical,CA:TRUE",
                 "-addext", "keyUsage=critical,keyCertSign,cRLSign", *pw, cwd=d)
    comunes = "basicConstraints = critical, CA:FALSE\nkeyUsage = critical, digitalSignature\n" \
              "subjectKeyIdentifier = hash\nauthorityKeyIdentifier = keyid, issuer\n"
    (d / "servidor.ext").write_text(comunes + "extendedKeyUsage = serverAuth\nsubjectAltName = IP:127.0.0.1\n")
    (d / "cliente.ext").write_text(comunes + "extendedKeyUsage = clientAuth\n")
    equipos = [("pasarela", "pasarela-ur3e", "servidor.ext", "ca"),
               ("cliente-a", "cliente-a", "cliente.ext", "ca"),
               ("cliente-b", "cliente-b", "cliente.ext", "ca"),
               # P6: certificado "de cliente" emitido con serverAuth (uso no permitido)
               ("cliente-servidor", "cliente-a", "servidor.ext", "ca"),
               # cliente-a pero firmado por la CA de otro estudiante (P5)
               ("cliente-otra-ca", "cliente-a", "cliente.ext", "otra")]
    for nombre, cn, ext, ca in equipos:
        _openssl("req", "-new", "-newkey", "rsa:2048", "-keyout", f"{nombre}.key", "-out", f"{nombre}.csr",
                 "-subj", f"/CN={cn}", *pw, cwd=d)
        _openssl("x509", "-req", "-in", f"{nombre}.csr", "-CA", f"{ca}.crt", "-CAkey", f"{ca}.key",
                 "-CAcreateserial", "-days", "1", "-sha256", "-extfile", ext, "-out", f"{nombre}.crt", *pi, cwd=d)


# ---------------------------------------------------------------------------
# Servidor de eco de pruebas que cuenta las conexiones que recibe
# ---------------------------------------------------------------------------
class Eco:
    def __init__(self):
        self.servidor = socket.create_server(("127.0.0.1", 0))
        self.puerto = self.servidor.getsockname()[1]
        self.conexiones = 0
        self.abiertas: list = []
        self.cerradas_por_el_otro = 0
        threading.Thread(target=self._aceptar, daemon=True).start()

    def _aceptar(self):
        while True:
            try:
                c, _ = self.servidor.accept()
            except OSError:
                return
            self.conexiones += 1
            self.abiertas.append(c)
            threading.Thread(target=self._atender, args=(c,), daemon=True).start()

    def _atender(self, c):
        try:
            while d := c.recv(65536):
                c.sendall(d)
            self.cerradas_por_el_otro += 1   # la pasarela cerró su lado (FIN)
        except OSError:
            pass

    def cortar_todo(self):
        """Simula que el robot se apaga: cierra todas sus conexiones."""
        for c in self.abiertas:
            try:
                c.shutdown(socket.SHUT_RDWR)
                c.close()
            except OSError:
                pass

    def cerrar(self):
        try:
            self.servidor.shutdown(socket.SHUT_RDWR)   # despierta al hilo bloqueado en accept()
        except OSError:
            pass
        self.servidor.close()
        self.cortar_todo()


def esperar(condicion, limite=5.0):
    fin = time.monotonic() + limite
    while time.monotonic() < fin:
        if condicion():
            return True
        time.sleep(0.05)
    return False


# ---------------------------------------------------------------------------
class PruebasPasarela(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("openssl"):
            raise unittest.SkipTest("hace falta la orden openssl")
        cls.dir = Path(tempfile.mkdtemp(prefix="pki-pruebas-"))
        crear_pki(cls.dir)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def setUp(self):
        self.eco = Eco()
        self.log = self.dir / f"{self.id().rsplit('.', 1)[-1]}.log"
        self.config = pas.Configuracion(
            escucha_ip="127.0.0.1", escucha_puerto=0,                # puerto libre cualquiera
            destino_ip="127.0.0.1", destino_puerto=self.eco.puerto,
            ca=self.dir / "ca.crt", certificado=self.dir / "pasarela.crt", clave=self.dir / "pasarela.key",
            autorizados=["cliente-a"], handshake_s=1.5, conexion_destino_s=2, max_clientes=8,
            registro=self.log)
        self.arrancar()

    def arrancar(self):
        registro = pas.crear_registro(self.config.registro, en_pantalla=False)
        contexto = pas.crear_contexto(self.config, CLAVE)
        self.pasarela = pas.Pasarela(self.config, contexto, registro)
        self.direccion = self.pasarela.escuchar()
        self.hilo = threading.Thread(target=self.pasarela.servir, daemon=True)
        self.hilo.start()

    def tearDown(self):
        self.pasarela.detener(espera_s=3)
        self.eco.cerrar()
        for h in logging.getLogger("pasarela").handlers:
            h.close()

    # -- utilidades -----------------------------------------------------------
    def contexto_cliente(self, cert="cliente-a", ca="ca", version_max=None):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_3 if version_max is None else ssl.TLSVersion.TLSv1_2
        if version_max is not None:
            ctx.maximum_version = version_max
        ctx.load_verify_locations(self.dir / f"{ca}.crt")
        if cert:
            ctx.load_cert_chain(self.dir / f"{cert}.crt", self.dir / f"{cert}.key", password=CLAVE)
        return ctx

    def conectar(self, **kw):
        ctx = self.contexto_cliente(**kw)
        s = socket.create_connection(self.direccion, timeout=5)
        return ctx.wrap_socket(s, server_hostname="127.0.0.1")

    def registro(self):
        return self.log.read_text(encoding="utf-8")

    # -- P1 ------------------------------------------------------------------
    def test_P01_escucha_solo_en_la_ip_configurada(self):
        self.assertEqual(self.direccion[0], "127.0.0.1")
        cfg = self.dir / "todas.json"
        cfg.write_text('{"escucha":{"ip":"0.0.0.0","puerto":3000},"destino":{"ip":"127.0.0.1","puerto":1},'
                       f'"tls":{{"ca":"{self.dir}/ca.crt","certificado":"{self.dir}/pasarela.crt",'
                       f'"clave":"{self.dir}/pasarela.key"}}}}')
        with self.assertRaises(ValueError):
            pas.cargar_configuracion(cfg)

    # -- P2 ------------------------------------------------------------------
    def test_P02_clave_cifrada_contrasena_incorrecta_no_arranca(self):
        self.assertTrue((self.dir / "pasarela.key").read_text().startswith("-----BEGIN ENCRYPTED PRIVATE KEY"))
        with self.assertRaises(ssl.SSLError):
            pas.crear_contexto(self.config, "contraseña-mala")

    # -- P3 ------------------------------------------------------------------
    def test_P03_rechaza_tls12(self):
        with self.assertRaises(ssl.SSLError) as e:
            self.conectar(version_max=ssl.TLSVersion.TLSv1_2)
        self.assertIn("PROTOCOL_VERSION", e.exception.reason or "")
        with self.conectar() as s:
            self.assertEqual(s.version(), "TLSv1.3")
            self.assertIn(s.cipher()[0], ("TLS_AES_256_GCM_SHA384", "TLS_CHACHA20_POLY1305_SHA256",
                                          "TLS_AES_128_GCM_SHA256"))

    # -- P4 (y C9: en TLS 1.3 el rechazo llega en la primera lectura) ----------
    def test_P04_exige_certificado(self):
        s = self.conectar(cert=None)                     # el handshake "termina" en el cliente...
        with self.assertRaises(ssl.SSLError) as e:
            s.recv(10)                                   # ...y el rechazo llega al leer
        self.assertIn("CERTIFICATE_REQUIRED", e.exception.reason or "")
        s.close()
        self.assertTrue(esperar(lambda: "no presentó certificado" in self.registro()))
        self.assertEqual(self.eco.conexiones, 0)

    # -- P5 ------------------------------------------------------------------
    def test_P05_rechaza_cliente_de_otra_ca(self):
        s = self.conectar(cert="cliente-otra-ca")
        with self.assertRaises(ssl.SSLError) as e:
            s.recv(10)
        self.assertIn("UNKNOWN_CA", e.exception.reason or "")
        s.close()
        self.assertTrue(esperar(lambda: "certificado del cliente no válido" in self.registro()))
        self.assertEqual(self.eco.conexiones, 0)

    # -- P6 ------------------------------------------------------------------
    def test_P06_rechaza_certificado_de_cliente_con_serverAuth(self):
        s = self.conectar(cert="cliente-servidor")
        with self.assertRaises(ssl.SSLError):
            s.recv(10)
        s.close()
        self.assertTrue(esperar(lambda: "certificate purpose" in self.registro()))
        self.assertEqual(self.eco.conexiones, 0)

    # -- P7 ------------------------------------------------------------------
    def test_P07_cliente_b_handshake_ok_y_cierre_sin_tocar_el_destino(self):
        with self.conectar(cert="cliente-b") as s:      # el handshake funciona
            self.assertEqual(s.version(), "TLSv1.3")
            self.assertEqual(s.recv(10), b"")           # cierre ordenado (close_notify) inmediato
        self.assertTrue(esperar(lambda: "CN no autorizado" in self.registro()))
        self.assertIn("CN=cliente-b", self.registro())
        self.assertEqual(self.eco.conexiones, 0)        # nunca se conectó al destino

    # -- P8 ------------------------------------------------------------------
    def test_P08_cliente_mudo_se_corta_al_agotar_el_tiempo(self):
        mudo = socket.create_connection(self.direccion)  # conecta y no hace el handshake
        mudo.settimeout(5)
        t0 = time.monotonic()
        self.assertEqual(mudo.recv(10), b"")             # la pasarela cierra
        self.assertLess(time.monotonic() - t0, 3)        # handshake_s = 1,5 s en las pruebas
        mudo.close()
        self.assertTrue(esperar(lambda: "no completó el handshake a tiempo" in self.registro()))

    # -- P9 ------------------------------------------------------------------
    def test_P09_registro_con_hora_ip_cn_version_suite_y_motivo(self):
        s = self.conectar()
        s.sendall(b"hola")
        s.recv(10)
        s.unwrap().close()                              # cierre ordenado: close_notify
        self.assertTrue(esperar(lambda: "cerrada:" in self.registro()))
        log = self.registro()
        self.assertRegex(log, r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d INFO +\[#\d+ 127\.0\.0\.1:\d+\] handshake OK · "
                              r"CN=cliente-a · TLSv1\.3 · TLS_\w+")
        self.assertRegex(log, r"cerrada: cerrada por el cliente · 4 B cliente→destino · 4 B destino→cliente")

    # -- P10 -----------------------------------------------------------------
    def test_P10_cuatro_clientes_y_uno_bloqueado(self):
        bloqueado = socket.create_connection(self.direccion)   # ocupa una sesión sin hablar
        clientes = [self.conectar() for _ in range(3)]
        for i, s in enumerate(clientes):
            s.sendall(f"cliente {i}".encode())
        for i, s in enumerate(clientes):
            self.assertEqual(s.recv(100), f"cliente {i}".encode())
        self.assertEqual(self.eco.conexiones, 3)
        for s in clientes:
            s.close()
        bloqueado.close()

    # -- P11 y P12 -----------------------------------------------------------
    def test_P11_P12_reenvio_integro_en_trozos_y_en_los_dos_sentidos(self):
        datos = os.urandom(1_000_000)                   # 1 MB aleatorio, enviado en trozos raros
        recibido = bytearray()
        s = self.conectar()
        # El cliente también lee y escribe a la vez desde dos hilos: usa el mismo
        # canal con cerrojo que la pasarela (un objeto TLS no admite dos hilos a la vez).
        canal = pas.CanalTLS(s)

        def leer():
            while len(recibido) < len(datos):
                trozo = canal.recv(65536, 10)
                if not trozo:
                    break
                recibido.extend(trozo)
        lector = threading.Thread(target=leer)
        lector.start()
        for i in range(0, len(datos), 7777):
            canal.sendall(datos[i:i + 7777])
        lector.join(15)
        s.settimeout(2)
        s.unwrap()
        s.close()
        self.assertEqual(bytes(recibido), datos)
        self.assertEqual(self.eco.conexiones, 1)        # una conexión con el destino por cliente

    # -- P13 -----------------------------------------------------------------
    def test_P13_destino_inalcanzable_cierre_tls_ordenado(self):
        libre = socket.create_server(("127.0.0.1", 0))  # un puerto en el que luego no escucha nadie
        self.config.destino_puerto = libre.getsockname()[1]
        libre.close()
        with self.conectar() as s:
            self.assertEqual(s.recv(10), b"")           # b'' = close_notify recibido (cierre ordenado)
        self.assertTrue(esperar(lambda: "no se puede conectar con el destino" in self.registro()))

    # -- P14 y P15 -----------------------------------------------------------
    def test_P14_P15_el_destino_se_cae(self):
        with self.conectar() as s:
            s.sendall(b"x")
            self.assertEqual(s.recv(10), b"x")
            self.eco.cortar_todo()                      # "el robot se apaga"
            s.settimeout(3)
            self.assertEqual(s.recv(10), b"")           # el cliente se entera: conexión cerrada
        self.assertTrue(esperar(lambda: "el destino cerró la conexión" in self.registro()))

    def test_P14_P15_el_cliente_cierra_y_se_cierra_el_destino(self):
        s = self.conectar()
        s.sendall(b"x")
        s.recv(10)
        s.unwrap().close()                              # cierre ordenado del cliente
        self.assertTrue(esperar(lambda: self.eco.cerradas_por_el_otro == 1))
        self.assertTrue(esperar(lambda: "cerrada: cerrada por el cliente" in self.registro()))
        self.assertTrue(esperar(lambda: self.pasarela.sesiones_activas == 0))

    def test_P15_el_cliente_se_corta_sin_close_notify(self):
        s = self.conectar()
        s.sendall(b"x")
        s.recv(10)
        socket.socket.close(s)                          # cierre TCP "a lo bruto", sin TLS
        s.close()
        self.assertTrue(esperar(lambda: "sin close_notify" in self.registro()))
        self.assertTrue(esperar(lambda: self.eco.cerradas_por_el_otro == 1))

    def test_P14_P15_el_destino_se_queda_callado_cable_cortado(self):
        # Sin FIN ni RST: el destino simplemente deja de enviar (cable del robot desconectado)
        self.config.silencio_destino_s = 0.8
        with self.conectar() as s:
            s.settimeout(5)
            t0 = time.monotonic()
            self.assertEqual(s.recv(10), b"")           # la pasarela cierra (close_notify)
            self.assertLess(time.monotonic() - t0, 3)
        self.assertTrue(esperar(lambda: "no envía datos desde hace" in self.registro()))

    # -- P16 -----------------------------------------------------------------
    def test_P16_parada_ordenada(self):
        clientes = [self.conectar() for _ in range(2)]
        for s in clientes:
            s.sendall(b"x")
            s.recv(10)
        self.pasarela.detener(espera_s=3)
        for s in clientes:
            s.settimeout(3)
            self.assertEqual(s.recv(10), b"")           # close_notify recibido
            s.close()
        self.assertEqual(self.pasarela.sesiones_activas, 0)
        self.assertIn("pasarela detenida", self.registro())
        with self.assertRaises(OSError):                # ya no acepta conexiones
            socket.create_connection(self.direccion, timeout=1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
