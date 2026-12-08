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
| 1 | PKI propia con OpenSSL: CA, pasarela, cliente-a y cliente-b; prueba de humo | ⏳ |
| 2 | Diseño de la pasarela: conexiones, hilos y cierres | ⏳ |
| 3 | Pasarela contra un servidor de eco (requisitos P1–P16) | ⏳ |
| 4 | Cliente seguro (requisitos C1–C10) | ⏳ |
| 5 | Pasarela con el robot real y pruebas de aceptación | ⏳ |

## Seguridad del repositorio

Las claves privadas (`*.key`), los `.p12`, la carpeta `ca-privado/` y las configuraciones reales están en
`.gitignore`. Las contraseñas de las claves no están en ningún fichero: los programas las piden al arrancar.
