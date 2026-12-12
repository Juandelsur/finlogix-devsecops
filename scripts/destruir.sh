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

INTENTOS_MAXIMOS=3

# Incluye todos los buckets del stack, entre ellos aws-waf-logs-finlogix-<cuenta>
# (logs de AWS WAF), que se vacia igual que los demas antes de eliminar el stack.
# Excluimos los ya eliminados para poder reintentar tras un DELETE_FAILED.
vaciar_buckets() {
  local buckets bucket raw all total i chunk
  buckets=$(aws cloudformation describe-stack-resources --stack-name "$STACK_NAME" --region "$REGION" \
    --query "StackResources[?ResourceType=='AWS::S3::Bucket' && ResourceStatus!='DELETE_COMPLETE'].PhysicalResourceId" --output text)

  if [ -z "$buckets" ]; then
    echo "El stack no tiene buckets S3 (o no existe); continuo con la eliminacion del stack."
    return 0
  fi

  for bucket in $buckets; do
    echo "Vaciando $bucket (todas las versiones y delete markers)..."
    raw=$(aws s3api list-object-versions --bucket "$bucket" --region "$REGION" --output json)
    all=$(echo "$raw" | jq -c '[(.Versions // [])[], (.DeleteMarkers // [])[]] | map({Key, VersionId})')
    total=$(echo "$all" | jq 'length')

    if [ "$total" -eq 0 ]; then
      echo "  $bucket ya esta vacio."
      continue
    fi

    for ((i = 0; i < total; i += 1000)); do
      chunk=$(echo "$all" | jq -c --argjson i "$i" '.[$i:($i+1000)]')
      aws s3api delete-objects --bucket "$bucket" --region "$REGION" \
        --delete "{\"Objects\":$chunk,\"Quiet\":true}" >/dev/null
    done
    echo "  $bucket vaciado ($total objeto(s)/marcador(es))."
  done
}

# El ALB, WAF y S3 pueden entregar logs despues del vaciado y el bucket queda en
# DELETE_FAILED. En ese punto CloudFormation ya elimino la politica que permite
# la entrega, por lo que basta con vaciar otra vez y repetir la eliminacion.
for ((intento = 1; intento <= INTENTOS_MAXIMOS; intento++)); do
  vaciar_buckets

  echo "Eliminando el stack $STACK_NAME (intento $intento de $INTENTOS_MAXIMOS)..."
  aws cloudformation delete-stack --stack-name "$STACK_NAME" --region "$REGION"
  echo "Esperando a que termine..."
  if aws cloudformation wait stack-delete-complete --stack-name "$STACK_NAME" --region "$REGION"; then
    echo "Stack $STACK_NAME eliminado. finlogix-base y finlogix-auditoria siguen arriba."
    exit 0
  fi

  ESTADO=$(aws cloudformation describe-stacks --stack-name "$STACK_NAME" --region "$REGION" \
    --query "Stacks[0].StackStatus" --output text)
  if [ "$ESTADO" != "DELETE_FAILED" ]; then
    echo "El stack quedo en $ESTADO; no reintentamos." >&2
    exit 1
  fi
  echo "El stack quedo en DELETE_FAILED."
done

echo "No fue posible eliminar el stack $STACK_NAME tras $INTENTOS_MAXIMOS intentos; revisa sus eventos." >&2
exit 1
