# Fase 4 · El cliente seguro

**Alumno:** Manuel Narváez · **Fecha:** 13 de diciembre de 2026

Se parte del cliente de la práctica de TCP/IP
([rci-visualizador-ur3e](https://github.com/ManuelN12/rci-visualizador-ur3e), entrega final `be41b76`), que lee
la interfaz primaria del UR3e (puerto 30001) y le envía órdenes URScript. **Solo se cambia el transporte.**

## 1. Qué se reutiliza y qué cambia

| Fichero | Origen | Cambios |
|---|---|---|
| `cliente/ur_protocolo.py` | Práctica de TCP/IP | **Ninguno.** md5 `79756527cc938e5c1a5608c6dbc1c999`, idéntico al del visualizador |
| `herramientas/robot_falso.py` | Práctica de TCP/IP | **Ninguno.** md5 `a9cc2bf9392c112c7ec0b2edf1a7335a` |
| `cliente/ur_conexion.py` | Práctica de TCP/IP | Los sockets se piden a un **transporte** en vez de abrirlos con `socket.create_connection`; los mensajes de error y de cierre los redacta el transporte |
| `cliente/transporte.py` | Nuevo | `TransporteTCP` (directo, sin cifrar) y `TransporteTLS` (pasarela): toda la parte TLS |
| `cliente/visor.py`, `cliente/configuracion.py` | Práctica de TCP/IP | **Ninguno.** El visor 3D con PyBullet (md5 `ba301e6d…` y `a8c4a843…`) |
| `cliente_seguro.py` | Nuevo | Programa con menú y órdenes: ángulos, Home, stopj, URScript, medir tiempos, pruebas de la demostración y robot en 3D |

El cambio en `ur_conexion.py` se reduce a esto (diff completo: `git diff --no-index` contra el visualizador):

```diff
-            sock = socket.create_connection((self.ip, self.puerto), timeout=self.timeout_conexion)
+            sock = self.transporte.conectar(self.ip, self.puerto, self.timeout_conexion)
 ...
-                self.sock.close()
+                self.transporte.cerrar(self.sock)   # con TLS: close_notify antes de cerrar
 ...
-            self.cerrar(f"error de red ({exc})")
+            self.cerrar(self.transporte.describir_error(exc, self.ip, self.puerto))
 ...
-            self.cerrar("el robot ha cerrado la conexión")
+            self.cerrar(self.transporte.describir_cierre(sin_datos=self.bytes_conexion == 0))
```

El búfer que delimita los mensajes, la decodificación de los subpaquetes, la vigilancia de silencio y la
política de "una conexión nueva por orden" (error C210A0 del robot real) siguen siendo los mismos.

## 2. Requisitos C1–C10

| Req. | Cómo se cumple | Dónde | Prueba |
|---|---|---|---|
| C1 | IP y puerto de la pasarela y rutas de CA, certificado y clave en `config/cliente.json`. La contraseña se pide con `getpass` (o variable `CLIENTE_CLAVE`); con una incorrecta, mensaje claro y hasta 3 intentos | `cliente_seguro.py` | `test_C01` |
| C2 | `load_cert_chain` con el certificado y la clave de `cliente-a` | `TransporteTLS.__init__` | `test_C02_C04` |
| C3 | `PROTOCOL_TLS_CLIENT` (valida la cadena, el uso serverAuth y el nombre); solo la CA del laboratorio con `load_verify_locations`; `server_hostname` = IP de la pasarela, que se compara con la SAN | `TransporteTLS` | `test_C08c` (CA ajena, IP fuera de la SAN, certificado sin serverAuth) |
| C4 | `minimum_version = TLSv1_3` | `TransporteTLS.__init__` | `test_C02_C04` |
| C5 | Al conectar: versión, suite, sujeto, emisor, SAN y caducidad (con los días que quedan) | `TransporteTLS.describir_conexion` | `test_C05` |
| C6 | Mismo `ur_protocolo.py` y mismo `ConexionUR`; el primer estado leído directo y por la pasarela da los mismos ángulos; un `movej` enviado por la pasarela mueve el robot a donde se pide | `cliente/` | `test_C06_C07`, `test_C06_ordenes` |
| C7 | `--directo` en la línea de órdenes, o `"modo": "directo"` en la configuración; en el menú, opción 6 | `cliente_seguro.py` | `test_C06_C07` |
| C8 | Mensajes distintos (abajo) | `TransporteTLS.describir_error` / `describir_cierre` | `test_C08a`…`test_C08e`, `test_C08_los_cinco_mensajes_son_distintos` |
| C9 | El rechazo del certificado del cliente se trata en `ConexionUR.leer()` (primera lectura), no solo al conectar | `ur_conexion.py` | `test_C08d_C09` |
| C10 | `medir -n 20 --comparar`: para cada petición, tiempo de conexión TCP, de handshake TLS y hasta el primer estado del robot; guarda un CSV en `medidas/` | `cliente_seguro.py` | `test_C10` |

**Mensajes del C8** (texto real del programa):

| Situación | Mensaje |
|---|---|
| Pasarela inalcanzable | `LA PASARELA NO RESPONDE: 10.172.21.30:3000 no contesta (tiempo agotado). ¿IP correcta? ¿Estás en la misma red? ¿Hay un cortafuegos?` (o `INALCANZABLE: no hay ruta…`) |
| Conexión rechazada | `CONEXIÓN RECHAZADA: en 10.172.21.30:3000 no escucha nadie. ¿Está arrancada la pasarela? ¿Es el puerto correcto?` |
| Certificado de la pasarela no válido | `CERTIFICADO DE LA PASARELA NO VÁLIDO: <motivo>. Conexión abortada (posible suplantación).` Motivos: la IP no está en la SAN, no lo ha firmado la CA del laboratorio, su CA raíz no es la del laboratorio, está caducado, no está emitido para servidores |
| Certificado del cliente rechazado | `LA PASARELA HA RECHAZADO TU CERTIFICADO: <motivo>` (no has presentado certificado, no lo ha firmado la CA del laboratorio, no está emitido para clientes…) |
| Cerrada tras el handshake | `LA PASARELA CERRÓ LA CONEXIÓN DESPUÉS DEL HANDSHAKE: o tu certificado (CN) no está autorizado, o la pasarela no ha podido conectar con el robot. El motivo exacto está en el registro de la pasarela.` |
| Extra: TLS contra un puerto sin TLS | `EN 10.172.21.203:30001 NO HAY UN SERVIDOR TLS: ¿es el puerto del robot (sin TLS)…? Para ir directo al robot usa --directo.` |

Los dos últimos casos de la tabla del enunciado ("cliente no autorizado" y "robot no disponible") son
**indistinguibles para el cliente**: en los dos la pasarela termina el handshake y cierra sin enviar datos.
Es intencionado: la pasarela no le explica a un cliente no autorizado por qué lo rechaza. El motivo está en
el registro de la pasarela.

**El robot en 3D (opción 8 del menú, o `cliente_seguro.py visor`).** Abre la ventana de PyBullet del visualizador
con **dos UR3e lado a lado**: el de la izquierda se mueve con los ángulos leídos directamente del robot (TCP) y el
de la derecha con los leídos a través de la pasarela (TLS). Si los dos se mueven igual, la pasarela no altera lo que
dice el robot (C6). Un solo hilo lee las dos conexiones por turnos y es el único que llama a PyBullet; si un robot deja
de recibir datos durante 1 s, se pinta de rojo (como en el notable del visualizador).

## 3. Pruebas en casa (robot falso)

Con todo en el mismo equipo, a través de la pasarela:

```
→ PASARELA 127.0.0.1:3000 · TLS 1.3 a través de la pasarela
cliente: conectado a 127.0.0.1:3000 desde 127.0.0.1:57278 · TLSv1.3 · suite TLS_AES_256_GCM_SHA384 (256 bits)
    certificado de la pasarela: commonName=pasarela-ur3e · emitido por commonName=CA Robot Lab - …
    SAN: 127.0.0.1 · caduca el 08/12/2027 … (quedan 359 días)
  [versión] URControl 5.15.0.123456
  q (°):     0.00    -90.00      0.00    -90.00      0.00      0.00   modo RUNNING
```

La misma lectura con `--directo` da los mismos ángulos. Un `movej([0.5, -1.2, 0.3, -1.57, 0, 0], …)` enviado
por la pasarela deja el brazo en 28.65°, −68.75°, 17.19° y −89.95°, que son esos radianes.

**Tiempos (C10), en el mismo equipo** (20 peticiones de cada tipo, alternadas, mediana en ms):

| Destino | TCP | Handshake TLS | Hasta el 1.er estado | Total |
|---|---|---|---|---|
| Directo (TCP) | 0,2 | — | 0,6 | 0,8 |
| Pasarela (TLS) | 0,2 | 2,5 | 1,4 | 4,1 |

En local el coste de TLS es sobre todo el handshake (cálculo de las claves y firma y verificación con RSA),
más el salto adicional por la pasarela. En el laboratorio habrá red de por medio y el robot real; esas
medidas son las que van al informe.
