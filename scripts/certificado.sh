#!/bin/bash
# Genera un certificado autofirmado para el ALB y lo importa en ACM. El ALB
# de este Lab no tiene dominio propio (solo el DNS *.us-east-1.elb.amazonaws.com
# que asigna AWS), por lo que no es posible emitir un certificado validado
# por una CA publica: se importa uno autofirmado, suficiente para habilitar
# el listener HTTPS en un entorno academico.
#
# La llave privada se genera y se usa en un directorio temporal fuera del
# repositorio, y se destruye de forma segura al terminar.
set -euo pipefail

REGION="${AWS_REGION:-us-east-1}"
DIAS_VALIDEZ=365
SAN="*.us-east-1.elb.amazonaws.com"

TMPDIR=$(mktemp -d)
trap 'rm -f "$TMPDIR/cert.pem"; shred -u "$TMPDIR/key.pem" 2>/dev/null || rm -f "$TMPDIR/key.pem"; rmdir "$TMPDIR" 2>/dev/null || true' EXIT

echo "Generando certificado autofirmado (RSA 2048, SAN=$SAN, $DIAS_VALIDEZ dias) en $TMPDIR..."
openssl req -x509 -newkey rsa:2048 -keyout "$TMPDIR/key.pem" -out "$TMPDIR/cert.pem" \
  -days "$DIAS_VALIDEZ" -nodes \
  -subj "/CN=$SAN" \
  -addext "subjectAltName=DNS:$SAN"

echo "Importando en ACM ($REGION)..."
CERT_ARN=$(aws acm import-certificate \
  --certificate "fileb://$TMPDIR/cert.pem" \
  --private-key "fileb://$TMPDIR/key.pem" \
  --tags Key=Proyecto,Value=FinLogix \
  --region "$REGION" \
  --query CertificateArn --output text)

echo "Certificado importado: $CERT_ARN"
echo "$CERT_ARN"
