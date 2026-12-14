# E2 · Diseño de la pasarela

**Alumno:** Manuel Narváez · **Fecha:** 8 de diciembre de 2026

La pasarela es **un único programa con dos papeles de red**: servidor TLS hacia los clientes (puerto 3000)
y cliente TCP hacia el robot (puerto 30001, interfaz primaria del UR3e), unidos por un reenvío de bytes
en los dos sentidos. No interpreta ni modifica los mensajes: el cliente y el robot ya se encargan de
delimitarlos (el UR3e con la longitud de 4 bytes al principio de cada mensaje).

## 1. Destino: por qué el puerto 30001

El cliente de la práctica de TCP/IP ([rci-visualizador-ur3e](https://github.com/ManuelN12/rci-visualizador-ur3e))
usa dos interfaces del UR3e: la primaria (30001, 10 Hz) y la de tiempo real (30003, 500 Hz). El enunciado
plantea un único puerto en la pasarela (3000) hacia "el puerto que ya usa tu comunicación". Se elige
**3000 → 30001** porque por la interfaz primaria se hace todo lo que se va a demostrar:

- **leer** el estado del robot: los 6 ángulos articulares (`q_actual`) y el modo del robot;
- **enviar órdenes** URScript (`movej`, `stopj`): el robot las acepta en ese mismo puerto.

El destino (IP y puerto) es configurable, así que la misma pasarela sirve para el servidor de eco
(Fase 3), el robot falso de la práctica anterior (pruebas en casa) y el UR3e real (Fase 5), sin tocar
el código.

## 2. Conexiones

```
                   C1 · TLS 1.3, autenticación mutua                    C2 · TCP en claro
 ┌────────────┐   (una por cliente)        ┌──────────────────────┐    (una por cliente autorizado)   ┌──────────┐
 │ Cliente A  │═══════════════════════════▶│ escucha 10.172.21.30 │                                   │  UR3e    │
 │ cliente-a  │                            │ :3000 (solo esa IP)  │──────────────────────────────────▶│  :30001  │
 └────────────┘                            │                      │                                   │          │
 ┌────────────┐                            │      PASARELA        │                                   │          │
 │ Cliente B  │═══════ handshake OK ══════▶│                      │   ✗ nunca se abre: no autorizado  │          │
 │ cliente-b  │◀══ close_notify y cierre ══│                      │                                   │          │
 └────────────┘                            └──────────────────────┘                                   └──────────┘
```

| Conexión | Quién la abre | Cuándo | Protección |
|---|---|---|---|
| Socket de escucha `10.172.21.30:3000` | Pasarela, al arrancar | Una sola vez | Solo en la IP de la red del laboratorio, no en `0.0.0.0` (P1) |
| C1 · cliente ↔ pasarela | El cliente | Cada vez que se conecta | TLS 1.3, certificado de cliente obligatorio y validado contra la CA del laboratorio |
| C2 · pasarela ↔ robot | La pasarela | Solo **después** de validar el certificado **y** comprobar que el CN está autorizado | Ninguna (el robot no admite TLS) |

Hay **una conexión C2 por cada cliente autorizado**: la pasarela no comparte una única conexión con el
robot entre varios clientes. Así cada cliente recibe exactamente su flujo de bytes, la pasarela no tiene
que entender los mensajes para repartirlos, y la caída de la conexión de un cliente no afecta a los demás.
La interfaz primaria del UR3e admite varias conexiones simultáneas.

Las órdenes del cliente original (`ConexionUR.enviar_orden`) abren **una conexión nueva por orden**,
para que el robot aplique el permiso de Local/Remote del momento del envío (error C210A0 de la práctica
anterior). A través de la pasarela eso significa un handshake TLS nuevo por orden, que también abre su
propia conexión C2. No hay que cambiar nada: es el mismo patrón, ahora protegido.

## 3. Hilos

```mermaid
flowchart TB
    subgraph P["Hilo principal"]
        A0["Arranque: lee config, pide contraseña (getpass),<br/>crea el contexto TLS, escucha en IP:3000"]
        A1{"accept()<br/>(espera 1 s y comprueba 'parar')"}
        A0 --> A1
        A1 -- "conexión nueva" --> A2["¿Hay hueco? (máx. N clientes)"]
        A2 -- "sí" --> A3["Lanza un hilo de sesión"] --> A1
        A2 -- "no" --> A4["Registra y cierra"] --> A1
        A1 -- "Ctrl+C" --> A5["parar.set(), deja de aceptar,<br/>espera a las sesiones"]
    end

    subgraph S["Hilo de sesión (uno por cliente)"]
        S1["Handshake TLS con tiempo límite (10 s)"]
        S2{"¿CN autorizado?"}
        S3["Conecta con el destino (robot)"]
        S4["Lanza el hilo robot → cliente"]
        S5["Él mismo copia cliente → robot"]
        S6["Cuando terminan los dos sentidos:<br/>cierra robot, close_notify al cliente, registra"]
        S1 -- "OK" --> S2
        S2 -- "sí" --> S3 -- "OK" --> S4 --> S5 --> S6
        S1 -- "falla" --> X1["Registra el motivo<br/>y cierra TCP"]
        S2 -- "no" --> X2["Registra 'CN no autorizado',<br/>close_notify y cierra"]
        S3 -- "falla" --> X3["Registra 'destino inalcanzable',<br/>close_notify y cierra"]
    end

    subgraph R["Hilo robot → cliente"]
        R1["recv del robot → sendall al cliente (TLS)"]
    end

    A3 -.-> S1
    S4 -.-> R1
```

| Hilo | Cuántos | Qué hace | Por qué existe |
|---|---|---|---|
| **Principal** | 1 | Carga la configuración y la contraseña, crea el contexto TLS, escucha y acepta conexiones. Al recibir `Ctrl+C`, activa el evento `parar` y espera a las sesiones | `accept()` bloquea: si el mismo hilo hiciera handshakes, un cliente lento retrasaría a todos (P10) |
| **Sesión** | 1 por cliente conectado | Hace el handshake (con tiempo límite), comprueba el CN, conecta con el robot, lanza el hilo robot→cliente y **él mismo** copia cliente→robot. Al final cierra todo y registra | El handshake se hace aquí y no en el principal: un cliente que conecta y no habla solo bloquea su propio hilo, y como mucho 10 s (P8, P10) |
| **Robot → cliente** | 1 por cliente autorizado | Lee del robot y escribe en el socket TLS del cliente | Hay que esperar datos de los dos lados a la vez; cada `recv` bloqueante va en su hilo |

**Cada cliente autorizado tiene dos hilos que reenvían, uno en cada sentido**: el de sesión
(cliente → robot) y el robot → cliente. El hilo de sesión es además el **único** que cierra las conexiones
de ese cliente. Así nunca hay dos hilos cerrando el mismo socket a la vez.

**Límite de clientes.** Un semáforo limita el número de sesiones simultáneas (configurable, 8 por defecto;
el requisito pide al menos 4). Sin límite, alguien podría abrir miles de conexiones y agotar los hilos del
equipo.

### Cómo se avisan los hilos entre sí

Cada sesión tiene un `threading.Event` llamado `fin`, y la pasarela uno global llamado `parar`.

- Los dos sentidos esperan datos con un tiempo límite corto (0,5 s, con `select`). Si no llega nada, no
  pasa nada: comprueban `fin` y `parar` y vuelven a esperar. Esto **no añade retardo a los datos**: cuando llegan
  bytes, `recv` vuelve en el acto. Solo sirve para que un hilo bloqueado se entere de que debe terminar.
- Cuando un sentido detecta el final (lectura de 0 bytes o excepción), lo registra y activa `fin`. El
  otro sentido lo ve en menos de 0,5 s y termina.
- Cuando los dos han terminado, el hilo de sesión cierra: primero el robot (`close`, que envía FIN) y
  después el cliente con `unwrap()` (envía `close_notify`) y `close`.

Se ha comprobado con las pruebas automáticas (`pruebas/test_pasarela.py`, una por requisito P1–P16):
1 MB reenviado en los dos sentidos a la vez llega íntegro, tres clientes se atienden mientras un cuarto
está conectado sin hacer el handshake, y los cierres de cada lado se detectan. Ver también el apartado 9.

## 4. Qué se cierra en cada caso

| Caso | Cómo lo detecta la pasarela | Qué cierra | Qué ve el cliente | Registro |
|---|---|---|---|---|
| **Handshake fallido**: sin certificado, CA desconocida, certificado sin `clientAuth`, TLS 1.2 | `wrap_socket` lanza `ssl.SSLError` | Solo el socket TCP del cliente (no hay sesión TLS que cerrar). El robot no se toca | Alerta TLS (p. ej. `certificate required`) | IP, motivo del error |
| **Cliente que conecta y no habla** | `wrap_socket` lanza `TimeoutError` a los 10 s | El socket TCP del cliente | Conexión cerrada | IP, "handshake sin completar en 10 s" |
| **Cliente no autorizado** (cliente-b) | Handshake correcto; su CN no está en la lista | `unwrap()` (close_notify) y cierre. **No se abre C2** | Handshake correcto y cierre inmediato | IP, CN, versión, suite, "CN no autorizado" |
| **Robot inalcanzable** | `create_connection` lanza `ConnectionRefusedError`, `TimeoutError` u `OSError` | `unwrap()` y cierre de C1 (P13) | Conexión cerrada tras el handshake | IP, CN, "no se puede conectar con 10.172.21.203:30001: …" |
| **El cliente se va** de forma ordenada | El sentido cliente→robot lee 0 bytes (recibió `close_notify`) | C2 (FIN al robot), después C1 | — | IP, CN, "cerrada por el cliente", bytes en cada sentido, duración |
| **El cliente se corta** (cable, proceso matado) | El sentido cliente→robot recibe `ssl.SSLEOFError` (TCP cerrado sin `close_notify`) o `ConnectionResetError` | C2, después C1 (sin `close_notify`: ya no hay nadie) | — | Igual, con "corte sin close_notify" |
| **El robot se cae** | El sentido robot→cliente lee 0 bytes o recibe una excepción | C2, después C1 con `close_notify` | La conexión se cierra ordenadamente: `recv` devuelve `b''` | IP, CN, "el destino cerró la conexión" |
| **Cable del robot desconectado** (no llega ni FIN ni RST) | El sentido robot→cliente lleva más de `silencio_destino_s` (1,5 s) sin datos; el UR3e envía su estado a 10 Hz | C2, después C1 con `close_notify` | Igual que la fila anterior | "el destino no envía datos desde hace 1.5 s (¿cable desconectado o robot colgado?)" |
| **Parada de la pasarela** (`Ctrl+C`) | El hilo principal recibe `KeyboardInterrupt` | Deja de aceptar (cierra el socket de escucha), activa `parar`; cada sesión cierra C2 y C1 con `close_notify`; el principal espera a los hilos (P16) | Conexión cerrada ordenadamente | "pasarela detenida", una línea por sesión cerrada |

Para distinguir un cierre ordenado de un corte (sexta fila), el socket TLS se crea con
`suppress_ragged_eofs=False`. Con el valor por defecto (`True`), Python devolvería `b''` también cuando
la conexión se corta sin `close_notify`, y los dos casos serían indistinguibles (prototipo: con `False`
se obtiene `SSLEOFError`).

## 5. Configuración y secretos

Fichero JSON (`config/pasarela.json`; en el repositorio solo `config/pasarela.ejemplo.json`):

```json
{
  "escucha":     {"ip": "10.172.21.30", "puerto": 3000},
  "destino":     {"ip": "10.172.21.203", "puerto": 30001},
  "tls": {
    "ca":          "~/pki/publico/ca.crt",
    "certificado": "~/pki/pasarela/pasarela.crt",
    "clave":       "~/pki/pasarela/pasarela.key"
  },
  "autorizados": ["cliente-a"],
  "tiempos":     {"handshake_s": 10, "conexion_destino_s": 5, "silencio_destino_s": 1.5},
  "max_clientes": 8,
  "registro":    "pasarela.log"
}
```

- `cliente-b` **no** está en `autorizados` (P7).
- La contraseña de `pasarela.key` **no** está en el fichero ni en el código (P2): se pide al arrancar con
  `getpass` (no se ve al teclearla) o se lee de la variable de entorno `PASARELA_CLAVE`, para arranques
  automáticos.
- Si la contraseña es incorrecta, o la clave no corresponde al certificado, `load_cert_chain` lanza
  `ssl.SSLError` y la pasarela no arranca, con un mensaje claro.

## 6. Contexto TLS de la pasarela

| Ajuste | Valor | Requisito |
|---|---|---|
| `SSLContext(PROTOCOL_TLS_SERVER)` | Contexto de servidor | — |
| `minimum_version` | `TLSVersion.TLSv1_3` | P3 |
| `load_cert_chain(crt, key, password)` | Identidad de la pasarela | P2 |
| `load_verify_locations(cafile=ca.crt)` | **Solo** la CA del laboratorio; no se usa `create_default_context`, que añadiría las CA del sistema | P5 |
| `verify_mode` | `CERT_REQUIRED` | P4 |
| Uso `clientAuth` | Lo comprueba OpenSSL en el lado servidor | P6 |
| `settimeout(10)` antes de `wrap_socket` | Límite del handshake | P8 |

## 7. Registro (fichero de log)

Una línea por suceso, con hora, IP:puerto del cliente y, cuando se conoce, CN, versión y suite (P9):

```
2026-12-10 10:15:02 INFO  [10.172.21.21:51544] handshake OK · CN=cliente-a · TLSv1.3 · TLS_AES_256_GCM_SHA384
2026-12-10 10:15:02 INFO  [10.172.21.21:51544] conectado con el destino 10.172.21.203:30001
2026-12-10 10:16:40 INFO  [10.172.21.21:51544] cerrada por el cliente · 312 B →robot · 1 204 880 B →cliente · 98,1 s
2026-12-10 10:17:05 WARNING [10.172.21.21:51560] rechazado: CN=cliente-b no autorizado · TLSv1.3 · TLS_AES_256_GCM_SHA384
2026-12-10 10:17:31 WARNING [10.172.21.21:51562] handshake fallido: PEER_DID_NOT_RETURN_A_CERTIFICATE
```

El módulo `logging` es seguro con hilos: varias sesiones pueden escribir a la vez sin mezclar líneas.

## 8. Separación entre la parte segura y el destino

El código que reenvía bytes no sabe si el otro extremo es un servidor de eco, el robot falso o el UR3e:
solo recibe un socket ya conectado. Para pasar de la Fase 3 a la Fase 5 **solo se cambia `destino` en la
configuración**. Si hubiera que tocar el código, el diseño no habría separado bien el reenvío del destino.

## 9. Dos hilos sobre un mismo socket TLS: problema encontrado y solución

Durante una sesión, un hilo lee del socket TLS del cliente mientras el otro escribe en él. Un objeto TLS de
OpenSSL **no admite que dos hilos lo usen a la vez**. En la Fase 3 la prueba de carga (1 MB en los dos
sentidos a la vez) lo confirmó:

| Entorno | Resultado sin protección |
|---|---|
| Python 3.13 + OpenSSL 3.x (entorno de desarrollo) | Correcto |
| Python 3.10.12 + **OpenSSL 3.0.2** (Ubuntu 22.04, como el PC del laboratorio) | **Falla**: a los ~186 KB la pasarela recibe registros corruptos (`WRONG_VERSION_NUMBER`) y corta la sesión |

**Solución, manteniendo los dos hilos por cliente:** la clase `CanalTLS` turna el acceso al objeto TLS con
un cerrojo (`threading.Lock`):

- El socket TLS pasa a modo **no bloqueante**. Cada `recv` o `send` se hace **dentro** del cerrojo y dura
  microsegundos: o hay datos y los devuelve, o lanza `SSLWantReadError` / `SSLWantWriteError`.
- La **espera** a que lleguen datos (o a que haya sitio para enviar) se hace **fuera** del cerrojo, con
  `select()`. Así, el hilo que espera datos del cliente nunca impide al otro hilo escribirle.
- Sobre el socket TCP del robot no hace falta cerrojo: un socket normal sí admite leer y escribir a la vez
  desde dos hilos (`CanalTCP` solo unifica la interfaz).

Con este cambio la prueba de carga pasa en los dos entornos (5 de 5 ejecuciones seguidas con OpenSSL 3.0.2).
Los **cierres** los sigue haciendo un único hilo (el de sesión), cuando los dos sentidos ya han terminado.
