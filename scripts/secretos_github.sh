#!/usr/bin/env bash
# Renueva los secretos del environment 'produccion' que usa el job de
# despliegue (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_SESSION_TOKEN) a
# partir de las credenciales temporales del perfil default de
# ~/.aws/credentials (las que entrega AWS Academy Learner Lab en cada
# sesion). Van al environment, no al repositorio: solo el job 'desplegar'
# (con revision manual) puede leerlos.
#
# Las credenciales nunca se escriben en disco ni se imprimen en pantalla:
# se leen con 'aws configure get' y se entregan a 'gh secret set' por
# entrada estandar, un secreto a la vez.
set -euo pipefail

PERFIL="default"
ENTORNO="produccion"
REPO=$(gh repo view --json nameWithOwner -q .nameWithOwner)

leer_credencial() {
  aws configure get "$1" --profile "$PERFIL"
}

AWS_ACCESS_KEY_ID=$(leer_credencial aws_access_key_id)
AWS_SECRET_ACCESS_KEY=$(leer_credencial aws_secret_access_key)
AWS_SESSION_TOKEN=$(leer_credencial aws_session_token)

if [ -z "$AWS_ACCESS_KEY_ID" ] || [ -z "$AWS_SECRET_ACCESS_KEY" ] || [ -z "$AWS_SESSION_TOKEN" ]; then
  echo "Faltan credenciales en el perfil '$PERFIL' de ~/.aws/credentials." >&2
  exit 1
fi

echo "Validando que las credenciales del perfil '$PERFIL' esten vigentes..."
if ! AWS_ACCESS_KEY_ID="$AWS_ACCESS_KEY_ID" \
    AWS_SECRET_ACCESS_KEY="$AWS_SECRET_ACCESS_KEY" \
    AWS_SESSION_TOKEN="$AWS_SESSION_TOKEN" \
    aws sts get-caller-identity >/dev/null; then
  echo "Las credenciales del perfil '$PERFIL' no son validas o ya vencieron." >&2
  echo "Renueva la sesion del Lab y vuelve a intentar." >&2
  exit 1
fi
echo "Credenciales vigentes."

echo "Cargando secretos en el environment '$ENTORNO' de $REPO..."
printf '%s' "$AWS_ACCESS_KEY_ID" | gh secret set AWS_ACCESS_KEY_ID --repo "$REPO" --env "$ENTORNO"
printf '%s' "$AWS_SECRET_ACCESS_KEY" | gh secret set AWS_SECRET_ACCESS_KEY --repo "$REPO" --env "$ENTORNO"
printf '%s' "$AWS_SESSION_TOKEN" | gh secret set AWS_SESSION_TOKEN --repo "$REPO" --env "$ENTORNO"

echo
echo "Secretos del environment '$ENTORNO' (solo nombre y fecha de actualizacion):"
gh secret list --repo "$REPO" --env "$ENTORNO"
