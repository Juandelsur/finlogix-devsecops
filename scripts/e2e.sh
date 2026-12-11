#!/usr/bin/env bash
# Pruebas de extremo a extremo de LogixPortal/LogixPay-API contra el DNS
# real del ALB, via HTTPS (certificado autofirmado: -k en cada curl).
#
# Requiere bash 4+ (arrays asociativos); en Mac usar el bash de Homebrew
# (/opt/homebrew/bin/bash), no el /bin/bash del sistema (3.2).
set -uo pipefail
# Sin 'set -e': cada caso se evalua y se reporta: un FALLA no debe abortar
# los casos restantes.

REGION="${AWS_REGION:-us-east-1}"
STACK_NAME="finlogix"

ALB=$(aws cloudformation describe-stacks --stack-name "$STACK_NAME" --region "$REGION" \
  --query "Stacks[0].Outputs[?OutputKey=='AlbDnsName'].OutputValue" --output text)
BASE_URL="https://$ALB"

TOTAL=0
FALLOS=0

verificar() {
  local descripcion="$1" esperado="$2" obtenido="$3"
  TOTAL=$((TOTAL + 1))
  if [ "$esperado" = "$obtenido" ]; then
    echo "OK    $descripcion (esperado=$esperado obtenido=$obtenido)"
  else
    FALLOS=$((FALLOS + 1))
    echo "FALLA $descripcion (esperado=$esperado obtenido=$obtenido)"
  fi
}

# Una sola peticion por caso: el cuerpo puede llevar un codigo TOTP de un
# solo uso, y repetir la llamada para leer status y body por separado lo
# invalidaria.
peticion() {
  local metodo="$1" ruta="$2" datos="${3:-}" token="${4:-}"
  local args=(-k -s -w $'\n%{http_code}' -X "$metodo" "$BASE_URL$ruta")
  if [ -n "$datos" ]; then
    args+=(-H "Content-Type: application/json" -d "$datos")
  fi
  if [ -n "$token" ]; then
    args+=(-H "Authorization: Bearer $token")
  fi
  curl "${args[@]}"
}

cuerpo_de() { printf '%s' "$1" | sed '$d'; }
estado_de() { printf '%s' "$1" | tail -n1; }

login() {
  local usuario="$1" password="$2" mfa="$3"
  peticion POST /api/v1/auth/login \
    "{\"usuario\":\"$usuario\",\"password\":\"$password\",\"codigo_mfa\":\"$mfa\"}"
}

echo "DNS del ALB: $ALB"
echo "ADVERTENCIA: cada codigo TOTP sirve una sola vez. Cuando se pida un"
echo "codigo nuevo, espera a que el autenticador muestre uno distinto del"
echo "ya usado (ventanas de 30s)."
echo

declare -A TOKEN
declare -A PASSWORD

for usuario in transportista01 cliente01 auditor01; do
  echo "--- $usuario: login ---"
  read -r -s -p "Contraseña de $usuario: " password
  echo
  read -r -p "Código MFA de $usuario (recien generado): " mfa

  resp=$(login "$usuario" "$password" "$mfa")
  estado=$(estado_de "$resp")
  cuerpo=$(cuerpo_de "$resp")
  verificar "login correcto de $usuario" "200" "$estado"

  TOKEN[$usuario]=$(printf '%s' "$cuerpo" | jq -r '.access_token // empty')
  PASSWORD[$usuario]="$password"
done
echo

echo "--- Filtrado de liquidaciones por titular ---"
for usuario in transportista01 cliente01; do
  resp=$(peticion GET /api/v1/liquidaciones "" "${TOKEN[$usuario]}")
  estado=$(estado_de "$resp")
  cuerpo=$(cuerpo_de "$resp")
  verificar "GET liquidaciones de $usuario -> 200" "200" "$estado"

  propias=$(printf '%s' "$cuerpo" | jq -r --arg u "$usuario" '[.[] | select(.titular == $u)] | length')
  echo "      $usuario ve $propias liquidaciones propias"
  mayor_que_cero="false"
  if [ "${propias:-0}" -gt 0 ] 2>/dev/null; then
    mayor_que_cero="true"
  fi
  verificar "$usuario ve al menos una liquidacion propia" "true" "$mayor_que_cero"

  otros=$(printf '%s' "$cuerpo" | jq -r --arg u "$usuario" '[.[] | select(.titular != $u)] | length')
  verificar "$usuario solo ve sus propias liquidaciones (ajenas)" "0" "$otros"
done

resp=$(peticion GET /api/v1/liquidaciones "" "${TOKEN[auditor01]}")
estado=$(estado_de "$resp")
cuerpo=$(cuerpo_de "$resp")
verificar "GET liquidaciones de auditor01 -> 200" "200" "$estado"

titulares=$(printf '%s' "$cuerpo" | jq -r '[.[].titular] | unique | length')
echo "      auditor01 ve liquidaciones de $titulares titulares"
mas_de_un_titular="false"
if [ "${titulares:-0}" -gt 1 ] 2>/dev/null; then
  mas_de_un_titular="true"
fi
verificar "auditor01 ve liquidaciones de mas de un titular" "true" "$mas_de_un_titular"
echo

echo "--- Rechazo explicito por grupo (parametro titular) ---"
resp=$(peticion GET "/api/v1/liquidaciones?titular=cliente01" "" "${TOKEN[transportista01]}")
verificar "transportista01 pide titular=cliente01 -> 403" "403" "$(estado_de "$resp")"
verificar "cuerpo del 403 (transportista01)" "acceso_denegado" "$(cuerpo_de "$resp" | jq -r '.error // empty')"

resp=$(peticion GET "/api/v1/liquidaciones?titular=transportista01" "" "${TOKEN[cliente01]}")
verificar "cliente01 pide titular=transportista01 -> 403" "403" "$(estado_de "$resp")"
verificar "cuerpo del 403 (cliente01)" "acceso_denegado" "$(cuerpo_de "$resp" | jq -r '.error // empty')"

resp=$(peticion GET "/api/v1/liquidaciones?titular=cliente01" "" "${TOKEN[auditor01]}")
cuerpo=$(cuerpo_de "$resp")
verificar "auditor01 pide titular=cliente01 -> 200" "200" "$(estado_de "$resp")"
total=$(printf '%s' "$cuerpo" | jq -r 'length')
ajenas=$(printf '%s' "$cuerpo" | jq -r '[.[] | select(.titular != "cliente01")] | length')
echo "      auditor01 recibe $total liquidaciones de cliente01"
verificar "auditor01 recibe al menos una liquidacion" "true" "$([ "${total:-0}" -gt 0 ] 2>/dev/null && echo true || echo false)"
verificar "todas las liquidaciones recibidas son de cliente01" "0" "$ajenas"
echo

echo "--- Casos negativos de login (mismo mensaje de error) ---"

resp_pw=$(login transportista01 "contraseña-incorrecta-ABC123!" "000000")
estado_pw=$(estado_de "$resp_pw")
cuerpo_pw=$(cuerpo_de "$resp_pw")
verificar "contraseña incorrecta -> 401" "401" "$estado_pw"

resp_mfa=$(login transportista01 "${PASSWORD[transportista01]}" "000000")
estado_mfa=$(estado_de "$resp_mfa")
cuerpo_mfa=$(cuerpo_de "$resp_mfa")
verificar "codigo MFA incorrecto -> 401" "401" "$estado_mfa"

resp_inexistente=$(login "usuario-inexistente" "cualquier-cosa-ABC123!" "000000")
estado_inexistente=$(estado_de "$resp_inexistente")
cuerpo_inexistente=$(cuerpo_de "$resp_inexistente")
verificar "usuario inexistente -> 401" "401" "$estado_inexistente"

mensaje_pw=$(printf '%s' "$cuerpo_pw" | jq -r '.error')
mensaje_mfa=$(printf '%s' "$cuerpo_mfa" | jq -r '.error')
mensaje_inexistente=$(printf '%s' "$cuerpo_inexistente" | jq -r '.error')
verificar "mensaje de error identico (password incorrecta vs mfa incorrecto)" "$mensaje_pw" "$mensaje_mfa"
verificar "mensaje de error identico (password incorrecta vs usuario inexistente)" "$mensaje_pw" "$mensaje_inexistente"
echo

echo "--- Revocacion de token (GlobalSignOut) ---"
resp=$(peticion GET /api/v1/liquidaciones "" "${TOKEN[transportista01]}")
verificar "liquidaciones con token vigente -> 200" "200" "$(estado_de "$resp")"

aws cognito-idp global-sign-out --access-token "${TOKEN[transportista01]}" --region "$REGION" >/dev/null
echo "GlobalSignOut ejecutado para transportista01."

resp=$(peticion GET /api/v1/liquidaciones "" "${TOKEN[transportista01]}")
verificar "liquidaciones con token revocado -> 401" "401" "$(estado_de "$resp")"
echo

echo "=== Resumen: $((TOTAL - FALLOS))/$TOTAL casos OK ==="
if [ "$FALLOS" -gt 0 ]; then
  exit 1
fi
