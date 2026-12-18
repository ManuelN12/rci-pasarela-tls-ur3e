# Guía de laboratorio · Pasarela TLS para el UR3e

Chuleta para el día del robot real (Fase 5) y la demostración. Programas: `pasarela_tls_ur3e.exe` en Windows
(doble clic) o `python3 lanzador.py` en Linux; los dos muestran el mismo menú.

## A. En casa, antes de ir

1. **Certificado de la prueba "serverAuth"** (una vez), en Ubuntu:
   ```bash
   cd ~/pki && bash "/mnt/c/Users/Usuario/Documents/DEUSTO/SEMESTRE1/REDES DE COMUNICACIONES INDUSTRIALES/rci-pasarela-tls-ur3e/pki/emitir_cliente_serverauth.sh"
   ```
2. **Ensayo general con el robot falso**: robot falso + pasarela (`pasarela.casa-robot.json`) + cliente
   (`cliente.casa.json`): opciones 1, 2, 5 y todo el submenú 7 del cliente.
3. **Si vas a usar el `.exe` en Windows**: los ficheros de configuración buscan los certificados en
   `C:\Users\Usuario\pki`. Copia ahí solo lo público y las claves de los equipos (nunca `ca-privado/`):
   ```bash
   mkdir -p /mnt/c/Users/Usuario/pki
   cp -r ~/pki/publico ~/pki/pasarela ~/pki/cliente-a ~/pki/cliente-b ~/pki/cliente-serverauth /mnt/c/Users/Usuario/pki/
   cp -r ~/otra-ca /mnt/c/Users/Usuario/otra-ca     # solo ca.crt hace falta en el cliente
   ```
4. Lleva en el USB: el repositorio (o `dist\pasarela_tls_ur3e.zip`) y la carpeta de la PKI **sin `ca-privado/`**.

## B. En el laboratorio, montaje

| Paso | Qué hacer | Por qué |
|---|---|---|
| 1 | **Red por cable** en el PC de la pasarela y en el del cliente. Comprueba la IP: `ip a` (Linux) / `ipconfig` (Windows) | En la práctica del robot la Wi-Fi estaba filtrada: solo por cable se llegaba a los robots |
| 2 | Comprueba que llegas al robot **directo**: cliente con `--directo`, opción 1 (ángulos) | Si esto falla, el problema es de red, no de TLS |
| 3 | **Reemite el certificado de la pasarela con su IP real** (en el equipo donde está la CA, tu portátil): `cd ~/pki && bash …/pki/reemitir_pasarela.sh 10.172.21.XX` | La SAN debe tener la IP a la que se conecta el cliente; si no: `IP address mismatch` |
| 4 | Copia al PC de la pasarela: `publico/ca.crt`, `pasarela/pasarela.crt` y `pasarela.key`. A la VM o PC del cliente: `ca.crt`, `cliente-a`, `cliente-b`, `cliente-serverauth` y `~/otra-ca/ca.crt` | Cada clave solo en el equipo que la usa; `ca.key` no sale de tu portátil |
| 5 | `config/pasarela.json` (desde `pasarela.ejemplo.json`): `escucha.ip` = IP de la pasarela; `destino.ip` = IP del robot (.203, .204, .205 o .206), puerto 30001 | P1: escucha solo en esa IP |
| 6 | `config/cliente.json` (desde `cliente.ejemplo.json`): `pasarela.ip`, y `robot.ip` para `--directo` | C1, C7 |
| 7 | Robot en **Remote** antes de dar órdenes. Si el robot no se mueve, mira la consola: **C210A0** = la conexión se abrió con el robot en Local. El cliente abre una conexión por orden, así que basta con pasar a Remote y repetir la orden | Error de la práctica de TCP/IP, resuelto en `enviar_orden` y comprobado a través de la pasarela |
| 8 | Si la pasarela es Linux y no se puede conectar desde fuera: `sudo ufw status`; abre el 3000 solo para la red del laboratorio | Cortafuegos del PC |

## C. Demostración (en este orden)

**Antes de nada: Wireshark capturando en el PC de la pasarela**, en la interfaz de la red del laboratorio, y no
pararlo hasta el final.

| # | Qué enseñar | Cómo |
|---|---|---|
| 1 | Arrancar la pasarela con la contraseña de su clave | Lanzador → 1 → `pasarela.json` → contraseña |
| 2 | Cliente con cliente-a: versión TLS, suite y certificado de la pasarela | Lanzador → 2 → `cliente.json` → contraseña: se ve al conectar (opción 1) |
| 3 | Mismas operaciones que en la práctica de TCP/IP, mismo resultado | **Opción 8: dos UR3e en 3D**, el de la izquierda directo y el de la derecha por la pasarela, moviéndose igual. Desde otra ventana del cliente, opción 2 (Home) por la pasarela: los dos van a Home. También opción 1 (ángulos) en los dos modos (opción 6) |
| 4 | cliente-b: handshake correcto y cierre; línea del registro | Opción 7 → 1. En la ventana de la pasarela: `rechazado: CN no autorizado · CN=cliente-b` |
| 5 | Cliente sin certificado: mensaje del cliente | Opción 7 → 2: `LA PASARELA HA RECHAZADO TU CERTIFICADO: no has presentado certificado` |
| 6 | Cliente con la CA de otro estudiante: mensaje del cliente | Opción 7 → 3 (ruta del `ca.crt` de un compañero, o `~/otra-ca/ca.crt`): `CERTIFICADO DE LA PASARELA NO VÁLIDO: su CA raíz no es la CA del laboratorio` |
| 7 | Certificado con serverAuth | Opción 7 → 4: `no está emitido para clientes (falta clientAuth)`; registro: `unsuitable certificate purpose` |
| 8 | 4 clientes y uno bloqueado | Opción 7 → 5: los tres clientes reciben unos 60 estados en 6 s |
| 9 | Robot que se desconecta con un cliente conectado | Opción 1 y, mientras lee, desconectar el cable del robot: a los 1,5 s la pasarela registra `el destino no envía datos desde hace 1.5 s (¿cable desconectado o robot colgado?)` y cierra; el cliente muestra `la pasarela cerró la conexión…`. Si en vez de quitar el cable se apaga el controlador: `el destino cerró la conexión` |
| 10 | Diferencia de tiempo directo / pasarela | Opción 5 (20 peticiones de cada): tabla y CSV en `medidas/` |

**En la captura de Wireshark** (guárdala: *File → Save As* → `demostracion.pcapng`, va en la entrega):

| Filtro | Qué localizar |
|---|---|
| `tcp.port == 3000` | SYN / SYN-ACK / ACK; **Client Hello** y **Server Hello** (versión TLS 1.3 en `supported_versions`, suite elegida); los registros `Application Data` cifrados que llevan las órdenes (p. ej. el `movej`) |
| `tcp.port == 30001` | Los **mismos** mensajes en claro: botón derecho → *Follow → TCP Stream* y se lee `movej([...])`; los estados del robot (tipo 16) |
| `tcp.port == 3000 && tls.handshake.type == 1` | Un Client Hello por cada conexión: la de cliente-b, la del cliente sin certificado… |
| `tcp.port == 3000 && (tcp.flags.fin == 1 \|\| tls.alert_message)` | Corte de cliente-b (la pasarela cierra justo después del handshake: FIN tras pocos registros cifrados) y handshake fallido del cliente sin certificado (alerta cifrada de 24 B) |

Guarda también el registro de la pasarela (`registros/pasarela.log`) y el CSV de tiempos.

## D. Problemas frecuentes

| Síntoma | Causa probable | Solución |
|---|---|---|
| `CONEXIÓN RECHAZADA` | Pasarela no arrancada, puerto o IP equivocados, cortafuegos | Arrancar la pasarela; revisar `config/cliente.json`; `ufw` |
| `LA PASARELA NO RESPONDE` / `INALCANZABLE` | Red: Wi-Fi en vez de cable, otra subred | Cable; `ip a`; `ping` a la pasarela |
| `no está en la SAN` | Certificado de la pasarela emitido para otra IP (127.0.0.1 de casa) | Paso B.3 |
| `LA PASARELA CERRÓ LA CONEXIÓN DESPUÉS DEL HANDSHAKE` con cliente-a | La pasarela no llega al robot | Registro de la pasarela: `no se puede conectar con el destino`; revisar `destino.ip`, que el robot esté encendido |
| El robot no se mueve | Robot en Local (C210A0), parada de protección | Remote en la consola y repetir la orden |
| `No se puede cargar la clave` | Contraseña incorrecta | Repetir; son distintas la de la pasarela, la de los clientes y la de la CA |
| Python sin TLS 1.3 | Python muy antiguo en el PC (en el proyecto KUKA el PC del laboratorio tenía Python 3.7) | `python3 -c "import ssl; print(ssl.HAS_TLSv1_3)"` debe dar `True`; si no, usar el `.exe` |

## E. Demostración con URSim y dos equipos

```
          PORTÁTIL                                                          OTRO PC
 VM URSim (UR3e) ◀──TCP :30001── PASARELA (escucha en la IP del portátil) ◀══ TLS :3000 ══ CLIENTE (órdenes)
 VISOR 3D (opción 8): directo al URSim y a través de la pasarela
```

**Una vez, en casa:**

1. **Red de la VM de URSim en modo puente.** VirtualBox → Configuración de la VM → Red → *Conectado a:
   Adaptador puente*, sobre el adaptador con el que el portátil está en la red (Wi-Fi o Ethernet). Así URSim
   tiene una IP de la misma red que el otro PC. Dentro de URSim, en un terminal: `ip a` (línea `inet` de `eth0`).
2. **Certificado de la pasarela para la IP del portátil** (`ipconfig` → IPv4 del adaptador de la red). En Ubuntu:
   ```bash
   cd ~/pki && bash ".../pki/reemitir_pasarela.sh" 192.168.1.50      # SAN: esa IP y 127.0.0.1
   cp -r ~/pki/pasarela /mnt/c/Users/Usuario/pki/
   ```
   Si la IP del portátil cambia (otra red, DHCP), hay que repetirlo; "Preparar red" lo comprueba.
3. **Llevar al otro PC** (USB): `dist\pasarela_tls_ur3e.zip` (descomprimir) y, en `C:\Users\<usuario>\pki\`,
   solo `publico\`, `cliente-a\`, `cliente-b\` y `cliente-serverauth\`; además `otra-ca\ca.crt`. **Nunca**
   `pasarela\` ni `ca-privado\`: la clave de la pasarela solo en el portátil, la de la CA solo en tu Ubuntu.

**El día de la demostración:**

| Equipo | Paso |
|---|---|
| Portátil | Arrancar la VM → **URSim UR3** → en PolyScope encender el robot (*Inicializar → ON → START*); si tiene Control remoto activado, ponerlo en **Remote** |
| Portátil | Lanzador → **5 · Preparar red** → **1** (pasarela): IP del portátil y del URSim. Tiene que salir ✓ en el certificado y en "Se llega al robot" |
| Portátil | Lanzador → **1 · Pasarela** → `pasarela.json`. Cortafuegos de Windows: **Permitir** (también en redes públicas si la red es "Pública") |
| Portátil | Lanzador → **2 · Cliente** → `cliente.json` → opción **8**: los dos UR3e en 3D (directo y por la pasarela) |
| Otro PC | Lanzador → **5 · Preparar red** → **2** (cliente): IP del portátil y del URSim. Tiene que salir ✓ en "Se llega a la pasarela" |
| Otro PC | Lanzador → **2 · Cliente** → `cliente.json`: opción **2** (Home), **4** (`movej`), **3** (stopj), **7** (pruebas), **5** (tiempos). Los dos robots 3D del portátil y el de PolyScope se mueven a la vez |

**Wireshark en el portátil**, en el adaptador de la red (Wi-Fi o Ethernet): `tcp.port == 3000` es el tramo TLS que
llega del otro PC por la red; `tcp.port == 30001` es el tramo en claro hacia el URSim. Si el tramo 30001 no aparece
en ese adaptador (depende de cómo VirtualBox entrega el tráfico entre el portátil y la VM en modo puente), añade
también el adaptador de loopback o captura ese tramo desde el otro PC con el cliente en modo directo.
