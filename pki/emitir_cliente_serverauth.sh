#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Emite el certificado de la prueba de aceptación "cliente con un certificado
# emitido con serverAuth" (requisito P6). Uso, desde la carpeta ~/pki:
#
#     bash /ruta/al/repo/pki/emitir_cliente_serverauth.sh
#
# Resultado: ~/pki/cliente-serverauth/cliente-serverauth.crt y .key
#
# El CN es "cliente-a" (el cliente AUTORIZADO) a propósito: si la pasarela lo
# rechaza, es por el USO del certificado (serverAuth y no clientAuth), no por el
# nombre. Lo firma la CA del laboratorio: es un certificado válido, pero para
# otro papel. Pide dos contraseñas: la nueva de la clave (dos veces) y la de la CA.
# ---------------------------------------------------------------------------
set -euo pipefail

[ -f publico/ca.crt ] && [ -f ca-privado/ca.key ] || { echo "Ejecuta el script desde ~/pki (no encuentro la CA)"; exit 1; }
mkdir -p cliente-serverauth

cat > servidor_sin_san.ext << 'FIN'
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature
extendedKeyUsage = serverAuth
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid, issuer
FIN

openssl req -new -newkey rsa:2048 \
   -keyout cliente-serverauth/cliente-serverauth.key -out cliente-serverauth/cliente-serverauth.csr \
   -subj "/CN=cliente-a"
chmod 600 cliente-serverauth/cliente-serverauth.key

openssl x509 -req -in cliente-serverauth/cliente-serverauth.csr \
   -CA publico/ca.crt -CAkey ca-privado/ca.key -CAserial ca-privado/ca.srl \
   -days 365 -sha256 -extfile servidor_sin_san.ext -out cliente-serverauth/cliente-serverauth.crt

openssl verify -CAfile publico/ca.crt cliente-serverauth/cliente-serverauth.crt
openssl x509 -in cliente-serverauth/cliente-serverauth.crt -noout -subject -serial -ext extendedKeyUsage
