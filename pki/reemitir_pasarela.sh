#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Reemite el certificado de la pasarela para otra IP (la de la red donde se
# haga la demostración). Uso, desde la carpeta ~/pki:
#
#     bash reemitir_pasarela.sh 192.168.1.50                 (esa IP y 127.0.0.1)
#     bash reemitir_pasarela.sh 192.168.1.50 10.172.21.30    (varias IP y 127.0.0.1)
#
# 127.0.0.1 se añade siempre a la SAN, para seguir probando en un solo equipo
# (robot falso) sin volver a reemitir. Cada IP de la SAN es una dirección en la
# que el cliente acepta a la pasarela; la pasarela sigue escuchando solo en la IP
# de su configuración (P1).
#
# Por qué solo la pasarela: es el único certificado que lleva una IP (en la SAN).
# Los clientes se identifican por su CN, así que cliente-a y cliente-b siguen
# valiendo, y la CA también. Se genera una clave NUEVA (no se reutiliza la
# anterior) y una CSR nueva, y la CA la firma con el mismo pasarela.ext
# cambiando solo la línea subjectAltName.
#
# Pide tres contraseñas: la nueva de pasarela.key (dos veces) y la de la CA.
# ---------------------------------------------------------------------------
set -euo pipefail

[ $# -ge 1 ] || { echo "Indica la IP de la pasarela, por ejemplo: bash reemitir_pasarela.sh 192.168.1.50"; exit 1; }
SAN="IP:127.0.0.1"
for ip in "$@"; do
  [[ "$ip" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "No es una IP: $ip"; exit 1; }
  [ "$ip" = "127.0.0.1" ] || SAN="IP:${ip}, ${SAN}"
done
# Trabaja en la carpeta actual (~/pki), no en la del script: el script puede
# estar en el repositorio y la PKI en el disco de Linux.
[ -f publico/ca.crt ] && [ -f ca-privado/ca.key ] || { echo "Ejecuta el script desde ~/pki (no encuentro la CA)"; exit 1; }

# 1. Extensiones con la nueva IP (se guarda la versión anterior por si acaso)
[ -f pasarela.ext ] && cp pasarela.ext "pasarela.ext.anterior"
cat > pasarela.ext << FIN
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature
extendedKeyUsage = serverAuth
subjectAltName = ${SAN}
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid, issuer
FIN

# 2. Clave y CSR nuevas de la pasarela
openssl req -new -newkey rsa:2048 \
   -keyout pasarela/pasarela.key -out pasarela/pasarela.csr \
   -subj "/CN=pasarela-ur3e"
chmod 600 pasarela/pasarela.key

# 3. La CA firma (pide la contraseña de la CA)
openssl x509 -req -in pasarela/pasarela.csr \
   -CA publico/ca.crt -CAkey ca-privado/ca.key -CAserial ca-privado/ca.srl \
   -days 365 -sha256 -extfile pasarela.ext -out pasarela/pasarela.crt

# 4. Comprobaciones
openssl verify -CAfile publico/ca.crt pasarela/pasarela.crt
openssl x509 -in pasarela/pasarela.crt -noout -subject -serial -dates -ext subjectAltName
