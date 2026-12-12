#!/bin/bash
# Vacia (todas las versiones y delete markers) los buckets S3 del stack
# finlogix y elimina ese stack. Nunca toca los stacks permanentes
# finlogix-base (bucket de codigo) ni finlogix-auditoria: no se nombran en
# este script.
set -euo pipefail

STACK_NAME="finlogix"
REGION="${AWS_REGION:-us-east-1}"

echo "Esto eliminara el stack '$STACK_NAME' (y vaciara sus buckets S3) en $REGION."
echo "Los stacks permanentes finlogix-base y finlogix-auditoria no se tocan."
read -r -p "Escribe 'destruir' para confirmar: " CONFIRMACION
if [ "$CONFIRMACION" != "destruir" ]; then
  echo "Cancelado."
  exit 1
fi

# Incluye todos los buckets del stack, entre ellos aws-waf-logs-finlogix-<cuenta>
# (logs de AWS WAF), que se vacia igual que los demas antes de eliminar el stack.
# Excluimos los ya eliminados para poder reintentar tras un DELETE_FAILED.
BUCKETS=$(aws cloudformation describe-stack-resources --stack-name "$STACK_NAME" --region "$REGION" \
  --query "StackResources[?ResourceType=='AWS::S3::Bucket' && ResourceStatus!='DELETE_COMPLETE'].PhysicalResourceId" --output text)

if [ -z "$BUCKETS" ]; then
  echo "El stack no tiene buckets S3 (o no existe); continuo con la eliminacion del stack."
else
  for BUCKET in $BUCKETS; do
    echo "Vaciando $BUCKET (todas las versiones y delete markers)..."
    RAW=$(aws s3api list-object-versions --bucket "$BUCKET" --region "$REGION" --output json)
    ALL=$(echo "$RAW" | jq -c '[(.Versions // [])[], (.DeleteMarkers // [])[]] | map({Key, VersionId})')
    TOTAL=$(echo "$ALL" | jq 'length')

    if [ "$TOTAL" -eq 0 ]; then
      echo "  $BUCKET ya esta vacio."
      continue
    fi

    for ((i = 0; i < TOTAL; i += 1000)); do
      CHUNK=$(echo "$ALL" | jq -c --argjson i "$i" '.[$i:($i+1000)]')
      aws s3api delete-objects --bucket "$BUCKET" --region "$REGION" \
        --delete "{\"Objects\":$CHUNK,\"Quiet\":true}" >/dev/null
    done
    echo "  $BUCKET vaciado ($TOTAL objeto(s)/marcador(es))."
  done
fi

echo "Eliminando el stack $STACK_NAME..."
aws cloudformation delete-stack --stack-name "$STACK_NAME" --region "$REGION"
echo "Esperando a que termine..."
aws cloudformation wait stack-delete-complete --stack-name "$STACK_NAME" --region "$REGION"
echo "Stack $STACK_NAME eliminado. finlogix-base y finlogix-auditoria siguen arriba."
