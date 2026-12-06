#!/usr/bin/env python3
"""Autenticacion de usuarios de FinLogix en Amazon Cognito con MFA TOTP.

InitiateAuth, RespondToAuthChallenge, AssociateSoftwareToken y
VerifySoftwareToken se autentican con el propio SECRET_HASH/sesion, no con
credenciales de AWS (igual que en el backend, ver CognitoAutenticador); el
cliente de Cognito se configura sin firmar las peticiones. El client ID se
lee de los Outputs del stack y el client secret, de Secrets Manager: nunca
se escriben en este archivo.
"""
import base64
import getpass
import hashlib
import hmac
import json
import shutil
import subprocess
import sys

import boto3
from botocore import UNSIGNED
from botocore.config import Config

REGION = "us-east-1"
STACK_NAME = "finlogix"
SECRETO_CLIENTE_ID = "finlogix/cognito/app-client-secret"
EMISOR_TOTP = "FinLogix"


def outputs_stack():
    cf = boto3.client("cloudformation", region_name=REGION)
    salidas = cf.describe_stacks(StackName=STACK_NAME)["Stacks"][0]["Outputs"]
    return {o["OutputKey"]: o["OutputValue"] for o in salidas}


def client_secret():
    sm = boto3.client("secretsmanager", region_name=REGION)
    return sm.get_secret_value(SecretId=SECRETO_CLIENTE_ID)["SecretString"]


def claims(token):
    """Decodificamos la carga del JWT solo para mostrarla; Cognito ya validó la firma."""
    carga = token.split(".")[1]
    carga += "=" * (-len(carga) % 4)
    return json.loads(base64.urlsafe_b64decode(carga))


def mostrar_qr(uri):
    if shutil.which("qrencode"):
        subprocess.run(["qrencode", "-t", "ANSIUTF8", uri], check=False)


def main():
    if len(sys.argv) != 2:
        sys.exit(f"Uso: {sys.argv[0]} <usuario>")
    usuario = sys.argv[1]

    valores = outputs_stack()
    if "CognitoAppClientId" not in valores:
        sys.exit(f"El stack {STACK_NAME} no expone el Output CognitoAppClientId.")
    client_id = valores["CognitoAppClientId"]
    secreto = client_secret()

    def secret_hash(nombre_usuario):
        mensaje = (nombre_usuario + client_id).encode()
        digest = hmac.new(secreto.encode(), mensaje, hashlib.sha256).digest()
        return base64.b64encode(digest).decode()

    cognito = boto3.client("cognito-idp", region_name=REGION, config=Config(signature_version=UNSIGNED))

    parametros = {
        "USERNAME": usuario,
        "PASSWORD": getpass.getpass("Contraseña: "),
        "SECRET_HASH": secret_hash(usuario),
    }
    r = cognito.initiate_auth(ClientId=client_id, AuthFlow="USER_PASSWORD_AUTH", AuthParameters=parametros)

    while "ChallengeName" in r:
        reto, sesion = r["ChallengeName"], r["Session"]
        respuestas = {"USERNAME": usuario, "SECRET_HASH": secret_hash(usuario)}

        if reto == "NEW_PASSWORD_REQUIRED":
            respuestas["NEW_PASSWORD"] = getpass.getpass("Nueva contraseña: ")

        elif reto == "MFA_SETUP":
            asociacion = cognito.associate_software_token(Session=sesion)
            clave_totp = asociacion["SecretCode"]
            uri = f"otpauth://totp/{EMISOR_TOTP}:{usuario}?secret={clave_totp}&issuer={EMISOR_TOTP}"
            print(f"Clave de configuracion TOTP: {clave_totp}")
            print(f"URI: {uri}")
            mostrar_qr(uri)
            verificacion = cognito.verify_software_token(
                Session=asociacion["Session"],
                FriendlyDeviceName="finlogix-cli",
                UserCode=input("Código de la aplicación autenticadora: "),
            )
            sesion = verificacion["Session"]

        elif reto == "SOFTWARE_TOKEN_MFA":
            respuestas["SOFTWARE_TOKEN_MFA_CODE"] = input("Código MFA: ")

        else:
            sys.exit(f"Desafío no soportado: {reto}")

        r = cognito.respond_to_auth_challenge(
            ClientId=client_id, ChallengeName=reto, Session=sesion, ChallengeResponses=respuestas
        )

    resultado = r["AuthenticationResult"]
    datos = claims(resultado["AccessToken"])
    print(
        json.dumps(
            {
                "usuario": datos["username"],
                "grupos": datos.get("cognito:groups", []),
                "vigencia_segundos": resultado["ExpiresIn"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
