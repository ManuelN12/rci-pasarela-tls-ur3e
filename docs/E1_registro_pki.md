# E1 · Registro de la PKI

**Alumno:** Manuel Narváez · **Fecha:** 8 de diciembre de 2026
**Entorno:** Ubuntu en WSL (Windows), OpenSSL 3.5.5 (27 Jan 2026). Carpeta de trabajo: `~/pki`.

> **Identificador de la CA.** El profesor no asignó número de estudiante, así que la CA lleva el nombre
> del alumno sin tilde: `CN=CA Robot Lab - Manuel Narvaez`. La tilde se evita porque `-subj` no trata
> los caracteres no ASCII sin la opción `-utf8`.
>
> **IP de la pasarela.** Para las pruebas en casa, cliente y pasarela están en el mismo equipo y la SAN
> de la pasarela es `IP:127.0.0.1`. En el laboratorio se reemite **solo** el certificado de la pasarela
> con la IP asignada ([`pki/reemitir_pasarela.sh`](../pki/reemitir_pasarela.sh)): es el único que
> contiene una IP; la CA y los clientes no cambian.

## 1. Estructura de la PKI

```
~/pki/
├── ca-privado/   (drwx------)  ca.key, ca.srl         ← solo el propietario; nunca sale de aquí
├── publico/                    ca.crt                 ← se reparte a todos los equipos
├── pasarela/                   pasarela.key, .csr, .crt
├── cliente-a/                  cliente-a.key, .csr, .crt
├── cliente-b/                  cliente-b.key, .csr, .crt
├── pasarela.ext                extensiones que impone la CA al servidor
└── cliente.ext                 extensiones que impone la CA a los clientes
```

| Fichero | Pasarela | Cliente A | ¿Secreto? |
|---|---|---|---|
| `publico/ca.crt` | Sí | Sí | No |
| `pasarela/pasarela.crt` y `pasarela.key` | Sí | No | La clave, sí |
| `cliente-a/cliente-a.crt` y `cliente-a.key` | No | Sí | La clave, sí |
| `ca-privado/ca.key` | Nunca | Nunca | Sí, el que más |

Las claves se quedan en el disco de Linux (`~/pki`) y no en la carpeta del repositorio (`/mnt/c/...`):
en el disco de Windows montado en WSL los permisos de Linux no se aplican (todos los ficheros aparecen
como `-rwxrwxrwx`), así que `chmod 600` no protegería nada. Al repositorio solo se copian los `.crt` y
los `.ext` ([`pki/certificados/`](../pki/certificados)); `.gitignore` excluye `*.key`, `*.p12` y `ca-privado/`.

## 2. Tabla de certificados emitidos

| Titular (CN) | Emisor | N.º de serie | Válido desde → hasta (GMT) | Usos | SAN | Huella SHA-256 | `.crt` en | `.key` en |
|---|---|---|---|---|---|---|---|---|
| CA Robot Lab - Manuel Narvaez | Ella misma (autofirmado) | `4D2E32B289F198914D845CFE67E84DAD08197A05` | 08/12/2026 19:42:17 → 07/12/2028 19:42:17 | `CA:TRUE` (crítica); Certificate Sign, CRL Sign | — | `D4:16:6E:79:12:ED:73:BC:5E:BF:92:E9:5A:9E:32:6B:0B:22:DA:1A:E7:2C:54:39:EC:B6:D6:E9:94:3E:EB:D6` | Pasarela y clientes | Solo en `ca-privado/` |
| pasarela-ur3e | CA Robot Lab - Manuel Narvaez | `69EC296CDA0EA7442F4B0D92D3EB8975AF8C4444` | 08/12/2026 19:52:25 → 08/12/2027 19:52:25 | `CA:FALSE`; Digital Signature; TLS Web Server Authentication | IP:127.0.0.1 | `5F:C0:38:00:87:6B:D0:9B:DB:49:61:96:FE:8C:FD:CF:92:85:65:BD:C2:FB:E1:B2:29:52:79:1C:82:77:9F:42` | Pasarela | Pasarela |
| cliente-a | CA Robot Lab - Manuel Narvaez | `69EC296CDA0EA7442F4B0D92D3EB8975AF8C4446` | 08/12/2026 19:52:50 → 08/12/2027 19:52:50 | `CA:FALSE`; Digital Signature; TLS Web Client Authentication | — | `11:BB:15:DB:82:EF:7B:23:E5:D0:CD:43:4C:BD:C5:D5:2F:20:24:C3:EC:3A:F2:B5:D8:74:D6:FB:C0:58:61:9E` | Cliente A | Cliente A |
| cliente-b | CA Robot Lab - Manuel Narvaez | `69EC296CDA0EA7442F4B0D92D3EB8975AF8C4447` | 08/12/2026 19:53:05 → 08/12/2027 19:53:05 | `CA:FALSE`; Digital Signature; TLS Web Client Authentication | — | `C8:46:5B:E9:BE:46:F9:5D:69:17:A4:6E:77:4C:A0:B1:2E:31:F0:57:68:AF:50:11:E0:1A:9F:3E:B2:95:3E:F1` | Cliente B | Cliente B |

Los números de serie de los equipos son únicos pero no consecutivos (`…4444`, `…4446`, `…4447`): un
intento de firma de cliente-a con la contraseña de la CA equivocada consumió el `…4445`. Solo se
exige que sean únicos; son los que se usarían para revocar un certificado concreto.

Salida completa: [`pki/salidas/registro_certificados.txt`](../pki/salidas/registro_certificados.txt).

## 3. Verificación de la cadena y de las claves

```
$ openssl verify -CAfile publico/ca.crt pasarela/pasarela.crt cliente-a/cliente-a.crt cliente-b/cliente-b.crt
pasarela/pasarela.crt: OK
cliente-a/cliente-a.crt: OK
cliente-b/cliente-b.crt: OK
```

Cada clave corresponde a su certificado: la huella de la clave pública es la misma sacada del certificado
y de la clave privada.

```
$ openssl x509 -in pasarela/pasarela.crt -noout -pubkey | openssl sha256
SHA2-256(stdin)= aeafe7f7673d05a75aa75160f2ef64dbe183705766c7dbec142c92c0738fe46a
$ openssl pkey -in pasarela/pasarela.key -pubout | openssl sha256
SHA2-256(stdin)= aeafe7f7673d05a75aa75160f2ef64dbe183705766c7dbec142c92c0738fe46a
```

En un primer intento la contraseña tecleada era incorrecta y la segunda orden devolvió
`e3b0c442…b855`, que es la huella SHA-256 de una entrada **vacía**: `openssl pkey` falló y no pasó
ningún byte a `openssl sha256`.

**Fallo de confianza provocado** (verificación con la CA de otro estudiante):

```
$ openssl verify -CAfile ~/otra-ca/ca.crt pasarela/pasarela.crt
CN=pasarela-ur3e
error 20 at 0 depth lookup: unable to get local issuer certificate
error pasarela/pasarela.crt: verification failed
```

`~/otra-ca/ca.crt` es una CA creada solo para esta prueba (`CN=CA de otro estudiante`). Con ella como
ancla, OpenSSL no encuentra al emisor de `pasarela.crt` (error 20, en el eslabón 0 de la cadena).

## 4. Permisos de los ficheros de clave

```
-rw------- 1 manueln12 manueln12 1866 Dec  8 20:42 ca-privado/ca.key
-rw------- 1 manueln12 manueln12 1886 Dec  8 20:48 cliente-a/cliente-a.key
-rw------- 1 manueln12 manueln12 1886 Dec  8 20:48 cliente-b/cliente-b.key
-rw------- 1 manueln12 manueln12 1886 Dec  8 20:48 pasarela/pasarela.key
```

`ca-privado/` tiene `drwx------` (700). Las cuatro claves están **cifradas**: la primera línea es
`-----BEGIN ENCRYPTED PRIVATE KEY-----` y `openssl pkey -in … -noout` pide la contraseña.

**Política de contraseñas.** Cada clave tiene contraseña y la de la CA es distinta de la de los equipos:
quien arranca la pasarela (operador) no tiene por qué poder emitir certificados (administrador de la
PKI). Ninguna contraseña está en el código ni en la configuración: la pasarela y el cliente la piden al
arrancar con `getpass` (no se ve al teclearla). Así, quien copie el repositorio o un fichero de
configuración no obtiene nada, y quien copie una `.key` necesita además la contraseña (doble barrera:
permisos del sistema y cifrado).

## 5. Prueba de humo con OpenSSL

Pasarela y cliente de pruebas en el mismo equipo (dos terminales de WSL), con `tcpdump -i lo` capturando
el puerto 3000 en un tercer terminal ([`pki/salidas/prueba_humo.pcap`](../pki/salidas), 111 paquetes,
11 conexiones).

```bash
# Pasarela
openssl s_server -accept 3000 -tls1_3 \
   -cert pasarela/pasarela.crt -key pasarela/pasarela.key \
   -CAfile publico/ca.crt -Verify 1 -verify_return_error
# Cliente A
openssl s_client -connect 127.0.0.1:3000 -tls1_3 \
   -CAfile publico/ca.crt -cert cliente-a/cliente-a.crt -key cliente-a/cliente-a.key \
   -verify_ip 127.0.0.1 -verify_return_error
```

**Conexión correcta.** El cliente muestra `Verification: OK`, `Verify return code: 0 (ok)`,
`New, TLSv1.3, Cipher is TLS_AES_256_GCM_SHA384`, `Peer signature type: rsa_pss_rsae_sha256` y
`Negotiated TLS1.3 group: X25519MLKEM768`. La pasarela muestra el certificado recibido
(`subject=CN=cliente-a`) y las tres suites comunes, que son las tres únicas de TLS 1.3, todas de cifrado
autenticado: `TLS_AES_256_GCM_SHA384`, `TLS_CHACHA20_POLY1305_SHA256`, `TLS_AES_128_GCM_SHA256`.
Lo que se escribe en un terminal aparece en el otro.

> `X25519MLKEM768` es un intercambio de claves **híbrido post-cuántico** (X25519 clásico + ML-KEM-768),
> que OpenSSL 3.5 usa por defecto. Con OpenSSL 3.0 (PC del laboratorio) se negociará `X25519`.

**Variantes que deben fallar:**

| Variante | Cliente (`s_client`) | Pasarela (`s_server`) | Quién corta |
|---|---|---|---|
| Sin `-cert` ni `-key` | `tlsv13 alert certificate required` (alerta 116) | `peer did not return a certificate` | La pasarela: `-Verify 1` exige certificado |
| `-CAfile` de otro estudiante | `verify error:num=19:self-signed certificate in certificate chain` | `tlsv1 alert unknown ca` (alerta 48) | El cliente: no confía en la raíz de la cadena |
| `-verify_ip 10.172.21.99` | `verify error:num=64:IP address mismatch` | `ssl/tls alert bad certificate` (alerta 42) | El cliente: la IP no está en la SAN |
| `-tls1_2` | `tlsv1 alert protocol version` (alerta 70) | `unsupported protocol` | La pasarela: solo admite TLS 1.3 |

Observaciones:

- **Sin certificado:** el cliente llega a mostrar `Verify return code: 0 (ok)` y *después* recibe la
  alerta. En TLS 1.3 el cliente envía su certificado al final del handshake y el rechazo le llega cuando
  ya cree estar conectado; en Python aparecerá en la primera lectura, no al conectar (requisito C9).
- **CA de otro estudiante:** la pasarela envía la cadena completa (eslabón 0 `pasarela-ur3e`, eslabón 1
  la CA autofirmada). El cliente llega a una raíz que no está entre sus anclas: error 19. Con
  `openssl verify` sale el error 20 porque allí no se dispone del certificado de la CA.
  El cliente corta habiendo escrito 1467 bytes, frente a 3319 en la conexión correcta: no llega a
  enviar su certificado a una pasarela en la que no confía.
- **TLS 1.2:** el cliente escribe 191 bytes (Client Hello) y lee 7: un registro de alerta en claro
  (5 bytes de cabecera + nivel *fatal* + código 70). No hay Server Hello.
- Un intento con el servidor parado dio `Connection refused` (`errno=111`): es un fallo **TCP**
  (SYN respondido con RST), anterior a TLS.
- Al cerrar el cliente con `Ctrl+C`, la pasarela registró `unexpected eof while reading`: la conexión
  TCP se cerró sin la alerta `close_notify`, y el servidor no puede distinguirlo de un corte. Los
  programas de la práctica cierran con `unwrap()`.

## 6. La prueba de humo en Wireshark

| Conexión (puerto cliente) | Paquetes clave | Qué se ve |
|---|---|---|
| 35748 · correcta | 7 Client Hello · 9 Server Hello + 5 registros cifrados · 11 segundo vuelo del cliente (1859 B) · 12-13 dos *New Session Ticket* · 15 datos (27 B) | Handshake completo y datos cifrados |
| 42782 · servidor parado | 20 SYN · 21 RST, ACK | Conexión rechazada por TCP |
| 54908, 32966, 32930 · sin certificado | 29 segundo vuelo del cliente (110 B, sin certificado) · 30 *Application Data* de 24 B | La alerta `certificate_required` viaja **cifrada** |
| 43846, 48368 · CA de otro | 53 `Alert (Level: Fatal, Description: Unknown CA)` de 7 B | Alerta del cliente **en claro** |
| 60276, 46020 · IP ≠ SAN | 87 `Alert (Level: Fatal, Description: Bad Certificate)` de 7 B | Alerta del cliente **en claro** |
| 41226 · TLS 1.2 | 105 Client Hello (191 B) · 107 `Alert (Level: Fatal, Description: Protocol Version)` | Alerta de la pasarela en claro; no hay Server Hello |

**Client Hello (paquete 7, 1460 B, en claro).** Ofrece las tres suites de TLS 1.3, `supported_versions =
TLS 1.3` y un `key_share` de 1258 bytes con dos valores públicos: X25519MLKEM768 y X25519. Por eso el
Client Hello es tan grande: la clave pública de ML-KEM-768 ocupa 1184 bytes.

**Server Hello (paquete 9, en claro).** La pasarela elige `TLS_AES_256_GCM_SHA384`, `supported_versions
= TLS 1.3` y el grupo X25519MLKEM768 (su parte del intercambio: 1120 bytes).

Los campos de versión "antiguos" mienten a propósito, por compatibilidad con equipos intermedios que no
conocen TLS 1.3: la cabecera del registro del Client Hello dice TLS 1.0 y el campo de versión del
Server Hello dice TLS 1.2. La versión real se negocia en la extensión `supported_versions`, y Wireshark
(4.6) la usa para etiquetar la conexión como `TLSv1.3`. El paquete 2 de la captura aparece como
`TLSv1.2`: es el final de la primera prueba, cuyo handshake ocurrió antes de empezar a capturar;
sin ver el handshake, Wireshark solo tiene la versión de la cabecera del registro.

En la columna *Length* de Wireshark se ve el tamaño de la trama completa: 1526 bytes del Client Hello
= 1460 de datos TLS + 66 de cabeceras (14 Ethernet + 20 IP + 32 TCP con opciones).

**Desde ahí todo va cifrado.** El mismo paquete 9 lleva un *Change Cipher Spec* (solo de compatibilidad
con equipos intermedios antiguos; en TLS 1.3 no hace nada) y cinco registros *Application Data* de
23, 129, 1730, 281 y 69 bytes: EncryptedExtensions, CertificateRequest, Certificate (pasarela + CA),
CertificateVerify y Finished. **Los certificados no se ven en la red**: Wireshark no puede mostrar el
CN de la pasarela ni el del cliente.

**Por qué unas alertas se ven en claro y otras no.** Cada sentido de la conexión empieza a cifrar en
un momento distinto. La pasarela cifra todo lo que envía después del Server Hello, así que su alerta
`certificate_required` sale cifrada (24 B = 5 de cabecera + 2 de alerta + 1 de tipo + 16 de etiqueta
GCM). El cliente solo empieza a cifrar cuando ha validado a la pasarela y procesado su Finished. Si la
rechaza antes (CA desconocida, IP que no coincide), su alerta todavía sale en claro (7 B). La alerta de
TLS 1.2 es en claro porque ni siquiera hubo Server Hello.

## 7. Opciones de OpenSSL utilizadas

| Orden / opción | Qué hace |
|---|---|
| `openssl version` | Muestra la versión; la práctica requiere OpenSSL 3.x |
| `req` | Subcomando para peticiones de certificado (CSR) |
| `req -x509` | En lugar de una petición, genera directamente un certificado **autofirmado** (la CA) |
| `-newkey rsa:2048` | Genera a la vez un par de claves RSA de 2048 bits |
| `-sha256` | Algoritmo de resumen con el que se firma |
| `-days 730` / `-days 365` | Validez: 2 años la CA, 1 año los equipos (menos que la CA que los firma) |
| `-keyout` / `-out` | Dónde se guardan la clave privada y el certificado o la CSR |
| `-subj "/CN=…"` | Titular. En un autofirmado es también el emisor |
| `-addext "basicConstraints=critical,CA:TRUE"` | Marca el certificado como CA; *critical*: quien no entienda la extensión debe rechazarlo |
| `-addext "keyUsage=critical,keyCertSign,cRLSign"` | La clave de la CA solo sirve para firmar certificados y listas de revocación |
| `-noenc` | Deja la clave sin cifrar. **No se usa**, salvo en la CA de usar y tirar de la prueba de "otro estudiante" |
| `x509 -in … -noout -text` | Muestra un certificado en texto sin volver a escribirlo |
| `req -in … -noout -verify -subject` | Comprueba la firma de la CSR (quien la pide tiene la clave privada) y muestra su titular |
| `x509 -req -in` | Toma una CSR y la convierte en certificado firmado |
| `-CA` / `-CAkey` | Certificado (de ahí sale el emisor) y clave privada de la CA que firma |
| `-CAserial` / `-CAcreateserial` | Fichero donde la CA lleva los números de serie; la primera vez se crea con un valor aleatorio |
| `-extfile` | Extensiones que impone la CA (`pasarela.ext`, `cliente.ext`) |
| `chmod 700` / `chmod 600` | Carpeta de la CA y claves accesibles solo para su propietario |
| `pkey -in … -noout` | Abre la clave; si pide contraseña, está cifrada |
| `pkey -pubout` / `x509 -pubkey` | Extraen la clave pública de la clave privada y del certificado para comparar huellas |
| `verify -CAfile` | Construye la cadena hasta el ancla indicada y comprueba firmas, fechas y usos |
| `pkcs12 -export` | (Opcional, no usado) Empaqueta certificado, clave y CA en un `.p12` con contraseña |
| `s_server -accept 3000` | Servidor TLS de pruebas en el puerto 3000 |
| `-tls1_3` | Limita a TLS 1.3 |
| `-cert` / `-key` | Certificado y clave propios |
| `-Verify 1` (servidor) | **Exige** certificado al cliente (`-verify` solo lo pediría); profundidad máxima de la cadena 1 |
| `-verify_return_error` | Si la validación falla, corta la conexión en lugar de solo avisar |
| `s_client -connect IP:puerto` | Cliente TLS de pruebas |
| `-verify_ip` (cliente) | Comprueba que la IP figura en la SAN del certificado del servidor |
| `x509 -serial -dates -fingerprint -sha256 -ext …` | Datos para el registro de certificados (paso 9) |

Términos de la tabla de extensiones de los equipos:

| Extensión | Para qué sirve |
|---|---|
| `basicConstraints = critical, CA:FALSE` | El certificado no puede firmar otros: robar la clave de un equipo no permite fabricar certificados |
| `keyUsage = critical, digitalSignature` | La clave solo firma; en TLS 1.3 firma el handshake (*CertificateVerify*) |
| `extendedKeyUsage = serverAuth` / `clientAuth` | Papel permitido en TLS; un certificado de cliente no sirve como servidor ni al revés |
| `subjectAltName = IP:…` | (Solo la pasarela) IP a la que debe conectarse el cliente; si no coincide, el cliente rechaza |
| `subjectKeyIdentifier` / `authorityKeyIdentifier` | Identificadores que enlazan cada certificado con la clave de la CA que lo firmó |
