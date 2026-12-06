#!/usr/bin/env python3
"""Alta inicial de usuarios de FinLogix en el User Pool de Cognito.

Crea cada usuario con una contraseña temporal aleatoria (MessageAction
SUPPRESS: el Lab no tiene un dominio de correo configurado para que Cognito
la envie) y lo asigna a su grupo. Es idempotente: si el usuario ya existe,
no lo recrea ni le cambia la contraseña.
"""
import secrets
import string
import sys

import boto3
from botocore.exceptions import ClientError

REGION = "us-east-1"
STACK_NAME = "finlogix"

USUARIOS = {
    "transportista01": "transportistas",
    "cliente01": "clientes",
    "auditor01": "auditores",
}


def id_pool(cf):
    salidas = cf.describe_stacks(StackName=STACK_NAME)["Stacks"][0]["Outputs"]
    valores = {o["OutputKey"]: o["OutputValue"] for o in salidas}
    if "CognitoUserPoolId" not in valores:
        sys.exit(f"El stack {STACK_NAME} no expone el Output CognitoUserPoolId.")
    return valores["CognitoUserPoolId"]


def generar_password(longitud=16):
    mayus, minus, digitos = string.ascii_uppercase, string.ascii_lowercase, string.digits
    simbolos = "!@#$%^&*()-_=+?"
    obligatorios = [
        secrets.choice(mayus),
        secrets.choice(minus),
        secrets.choice(digitos),
        secrets.choice(simbolos),
    ]
    alfabeto = mayus + minus + digitos + simbolos
    resto = [secrets.choice(alfabeto) for _ in range(longitud - len(obligatorios))]
    caracteres = obligatorios + resto
    secrets.SystemRandom().shuffle(caracteres)
    return "".join(caracteres)


def usuario_existe(cognito, pool_id, usuario):
    try:
        cognito.admin_get_user(UserPoolId=pool_id, Username=usuario)
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "UserNotFoundException":
            return False
        raise


def crear_usuario(cognito, pool_id, usuario, grupo):
    if usuario_existe(cognito, pool_id, usuario):
        print(f"{usuario}: ya existe, no se recrea.")
        return

    password = generar_password()
    cognito.admin_create_user(
        UserPoolId=pool_id,
        Username=usuario,
        TemporaryPassword=password,
        MessageAction="SUPPRESS",
    )
    cognito.admin_add_user_to_group(UserPoolId=pool_id, Username=usuario, GroupName=grupo)
    print(f"{usuario} (grupo {grupo}): creado. Contraseña temporal (unica vez): {password}")


def main():
    cf = boto3.client("cloudformation", region_name=REGION)
    cognito = boto3.client("cognito-idp", region_name=REGION)

    pool_id_valor = id_pool(cf)
    print(f"User Pool: {pool_id_valor}")
    print("Las contraseñas temporales se muestran una sola vez; no se guardan en ningun archivo ni log.\n")

    for usuario, grupo in USUARIOS.items():
        crear_usuario(cognito, pool_id_valor, usuario, grupo)


if __name__ == "__main__":
    main()
