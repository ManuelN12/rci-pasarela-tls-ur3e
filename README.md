# Pasarela TLS para el UR3e

**Asignatura:** Redes de Comunicación Industriales · Máster en Automatización, Electrónica y Control Industrial · Universidad de Deusto
**Alumno:** Manuel Narváez
**Curso:** 2026–2027
**Práctica:** comunicación segura con el robot UR3e mediante una pasarela TLS

El UR3e acepta conexiones TCP sin cifrado ni autenticación: cualquier equipo de la red puede leer lo que se le
envía, modificarlo o hacerse pasar por él. Esta práctica **no cambia** esa comunicación, la **protege**:

```
  Cliente A (VM Linux)                 Pasarela (PC del laboratorio)                 UR3e
 ┌──────────────────────┐   C1: TLS 1.3   ┌──────────────────────────┐   C2: TCP     ┌─────────┐
 │ cliente_seguro.py    │═══════════════▶│ servidor TLS  :3000      │──────────────▶│ :30001  │
 │ (mismo protocolo UR) │◀═══════════════│ reenvío de bytes ⇄       │◀──────────────│         │
 └──────────────────────┘  cifrado y     │ cliente TCP hacia robot  │   en claro    └─────────┘
      cert. cliente-a      autenticación └──────────────────────────┘
                           mutua               cert. pasarela-ur3e
```

- **Pasarela:** servidor TLS hacia los clientes y cliente TCP hacia el robot. Exige certificado al cliente, comprueba
  que su CN está autorizado y, desde ese momento, solo copia bytes en los dos sentidos, sin interpretarlos.
- **Cliente seguro:** el cliente del UR3e de la práctica de TCP/IP
  ([rci-visualizador-ur3e](https://github.com/ManuelN12/rci-visualizador-ur3e)) con el transporte cambiado de TCP a TLS.
  Los mensajes que construye e interpreta no cambian.

Solo se usa la biblioteca estándar de Python (`ssl`, `socket`, `threading`, `json`, `logging`...).

## Estado

| Fase | Contenido | Estado |
|---|---|---|
| 1 | PKI propia con OpenSSL: CA, pasarela, cliente-a y cliente-b; prueba de humo | ✅ En casa (SAN 127.0.0.1). Registro en [`docs/E1_registro_pki.md`](docs/E1_registro_pki.md) |
| 2 | Diseño de la pasarela: conexiones, hilos y cierres | 📝 Pendiente de revisión del profesor: [`docs/E2_diseno_pasarela.md`](docs/E2_diseno_pasarela.md) |
| 3 | Pasarela contra un servidor de eco (requisitos P1–P16) | ✅ 16 pruebas automáticas superadas |
| 4 | Cliente seguro (requisitos C1–C10) | ✅ En casa con el robot falso; 14 pruebas automáticas. [`docs/F4_cliente_seguro.md`](docs/F4_cliente_seguro.md) |
| 5 | Pasarela con el robot y pruebas de aceptación | ✅ Demostración (18/12/2026) con URSim en otro PC: pasarela, cliente y visor 3D en el portátil; tramo TLS y tramo en claro capturados con Wireshark |

## Estructura

```
├── docs/
│   ├── E1_registro_pki.md     E1 · registro de la PKI, prueba de humo y análisis de la captura
│   ├── E2_diseno_pasarela.md  E2 · diseño: conexiones, hilos y qué se cierra en cada caso
│   ├── F4_cliente_seguro.md   Fase 4 · qué se reutiliza del cliente, requisitos C1–C10, mensajes y tiempos
│   ├── GUIA_LABORATORIO.md    chuleta para el laboratorio y la demostración
│   ├── ORDENES_DEMO.txt       órdenes movej listas para pegar en el cliente
│   └── img/                   capturas de pantalla para el informe
├── pki/
│   ├── certificados/          ca.crt y certificados de los equipos (solo la parte pública)
│   ├── salidas/               salidas de openssl para el informe (la captura .pcap no se versiona)
│   ├── pasarela.ext           extensiones del certificado de servidor
│   ├── cliente.ext            extensiones de los certificados de cliente
│   ├── reemitir_pasarela.sh   en el laboratorio: reemite el certificado de la pasarela con su IP real
│   └── emitir_cliente_serverauth.sh  certificado para la prueba "cliente con serverAuth" (P6)
├── cliente/
│   ├── ur_protocolo.py        decodificación de los mensajes del UR3e (SIN CAMBIOS, de la práctica de TCP/IP)
│   ├── ur_conexion.py         conexión con el robot (de la práctica de TCP/IP; solo cambia el transporte)
│   ├── transporte.py          TransporteTCP (directo) y TransporteTLS (pasarela)
│   ├── visor.py               visor 3D con PyBullet (SIN CAMBIOS, de la práctica de TCP/IP)
│   └── configuracion.py       convenio de ángulos del visor (SIN CAMBIOS, de la práctica de TCP/IP)
├── config/
│   ├── pasarela.ejemplo.json  configuración de ejemplo de la pasarela (laboratorio)
│   ├── pasarela.casa.json     Fase 3 en casa: escucha en 127.0.0.1, destino = servidor de eco
│   ├── pasarela.casa-robot.json  Fase 4 en casa: destino = robot falso (127.0.0.1:30001)
│   ├── cliente.ejemplo.json   configuración de ejemplo del cliente (laboratorio)
│   ├── cliente.casa.json      Fase 4 en casa
│   ├── pasarela.ursim.json    demostración: la pasarela reenvía al URSim (VM en otro PC)
│   └── cliente.ursim.json     demostración: cliente y visor 3D contra la pasarela y el URSim
├── herramientas/
│   ├── servidor_eco.py        servidor TCP de eco (hace de "robot" en la Fase 3)
│   ├── robot_falso.py         imita la interfaz primaria del UR3e (SIN CAMBIOS, de la práctica de TCP/IP)
│   └── preparar_red.py        asistente: escribe pasarela.json / cliente.json para URSim y varios equipos
├── pruebas/
│   ├── test_pasarela.py       una prueba automática por requisito (P1–P16)
│   └── test_cliente.py        pruebas del cliente (C1–C10)
├── medidas/                   CSV de los tiempos de respuesta (C10)
├── pasarela.py                la pasarela
├── cliente_seguro.py          el cliente seguro (menú y órdenes; 7: pruebas de la demostración; 8: robot en 3D)
├── lanzador.py                punto de entrada único con menú (el que se empaqueta en el .exe)
├── construir_exe.bat          Windows: crea dist\pasarela_tls_ur3e\pasarela_tls_ur3e.exe y su zip
├── README.md
└── .gitignore                 excluye claves, .p12, configuraciones reales, registros y capturas
```

La PKI completa (con las claves) vive en `~/pki`, en el disco de Linux, no en el repositorio.

## Ejecutable de Windows (como en el visualizador del UR3e)

Doble clic en `construir_exe.bat` (usa el entorno conda `ur3e`). Crea `dist\pasarela_tls_ur3e\pasarela_tls_ur3e.exe`
y `dist\pasarela_tls_ur3e.zip`. El `.exe` muestra un menú: 1 pasarela, 2 cliente seguro, 3 robot falso, 4 servidor
de eco, 5 preparar red (URSim y varios equipos: `docs/GUIA_LABORATORIO.md`, apartado E); se abre una vez por programa (una ventana cada uno). La configuración va en `config\` junto al `.exe`, y los
certificados se buscan en `%USERPROFILE%\pki` (ver `docs/GUIA_LABORATORIO.md`, apartado A).

En Linux no hace falta ejecutable: `python3 lanzador.py` muestra el mismo menú.

## Cómo ejecutar la pasarela

Requisitos: Linux (o WSL), Python 3.8 o posterior y la PKI de la Fase 1 en `~/pki`. No hace falta instalar
nada más: solo se usa la biblioteca estándar.

**Fase 3 (en casa, contra el servidor de eco).** Dos terminales en la carpeta del repositorio:

```bash
# Terminal 1 · el "robot" de pruebas
python3 herramientas/servidor_eco.py --ver-datos

# Terminal 2 · la pasarela (pide la contraseña de pasarela.key)
python3 pasarela.py --config config/pasarela.casa.json
```

Un tercer terminal hace de cliente con OpenSSL mientras no esté el cliente de la Fase 4:

```bash
openssl s_client -connect 127.0.0.1:3000 -tls1_3 -CAfile ~/pki/publico/ca.crt \
   -cert ~/pki/cliente-a/cliente-a.crt -key ~/pki/cliente-a/cliente-a.key -verify_ip 127.0.0.1
```

Lo que se escribe vuelve por el eco. El registro queda en `registros/pasarela.log`. `Ctrl+C` detiene la
pasarela ordenadamente.

**Fase 4 (en casa, con el robot falso).** Tres terminales en la carpeta del repositorio:

```bash
# Terminal 1 · robot falso (imita la interfaz primaria del UR3e en 127.0.0.1:30001)
python3 herramientas/robot_falso.py --quieto

# Terminal 2 · la pasarela, ahora hacia el robot falso
python3 pasarela.py --config config/pasarela.casa-robot.json

# Terminal 3 · el cliente seguro (menú); pide la contraseña de cliente-a.key
python3 cliente_seguro.py --config config/cliente.casa.json
```

Sin menú: `python3 cliente_seguro.py --config config/cliente.casa.json angulos --segundos 5`, y con
`--directo` va al robot sin pasar por la pasarela. Para comparar tiempos (C10):
`python3 cliente_seguro.py --config config/cliente.casa.json medir -n 20 --comparar`.

**En el laboratorio.** Copia `config/pasarela.ejemplo.json` a `config/pasarela.json`, pon la IP de la
pasarela en `escucha.ip` y la del robot en `destino.ip`, y arranca con `python3 pasarela.py`.

**Pruebas automáticas** (crean su propia PKI temporal; no usan `~/pki`):

```bash
python3 -m unittest -v pruebas.test_pasarela pruebas.test_cliente
```

## Seguridad del repositorio

Las claves privadas (`*.key`), los `.p12`, la carpeta `ca-privado/` y las configuraciones reales están en
`.gitignore`. Las contraseñas de las claves no están en ningún fichero: los programas las piden al arrancar.
