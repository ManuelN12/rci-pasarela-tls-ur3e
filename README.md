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
| 3 | Pasarela contra un servidor de eco (requisitos P1–P16) | ⏳ |
| 4 | Cliente seguro (requisitos C1–C10) | ⏳ |
| 5 | Pasarela con el robot real y pruebas de aceptación | ⏳ |

## Estructura

```
├── docs/
│   ├── E1_registro_pki.md     E1 · registro de la PKI, prueba de humo y análisis de la captura
│   ├── E2_diseno_pasarela.md  E2 · diseño: conexiones, hilos y qué se cierra en cada caso
│   └── img/                   capturas de pantalla para el informe
├── pki/
│   ├── certificados/          ca.crt y certificados de los equipos (solo la parte pública)
│   ├── salidas/               salidas de openssl para el informe (la captura .pcap no se versiona)
│   ├── pasarela.ext           extensiones del certificado de servidor
│   ├── cliente.ext            extensiones de los certificados de cliente
│   └── reemitir_pasarela.sh   en el laboratorio: reemite el certificado de la pasarela con su IP real
├── README.md
└── .gitignore                 excluye claves, .p12, configuraciones reales, registros y capturas
```

La PKI completa (con las claves) vive en `~/pki`, en el disco de Linux, no en el repositorio.

## Seguridad del repositorio

Las claves privadas (`*.key`), los `.p12`, la carpeta `ca-privado/` y las configuraciones reales están en
`.gitignore`. Las contraseñas de las claves no están en ningún fichero: los programas las piden al arrancar.
