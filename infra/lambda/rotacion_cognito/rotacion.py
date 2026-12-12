"""Rotacion del client secret del app client de Cognito (LogixPay-API).

Secrets Manager invoca los cuatro pasos (createSecret, setSecret, testSecret,
finishSecret). Al terminar finishSecret, la propia funcion se reinvoca de
forma asincrona para propagar el secreto a las instancias del ASG y retirar el
secreto anterior de Cognito.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
from datetime import datetime, UTC

import boto3
from botocore.exceptions import ClientError

# Etiquetas del secreto: identifican el secreto de Cognito asociado a cada
# version y el candado de la cadena de propagacion.
ETIQUETA_ACTUAL = "finlogix:cognito-secret-id-actual"
ETIQUETA_PENDIENTE = "finlogix:cognito-secret-id-pendiente"
ETIQUETA_CANDADO = "finlogix:propagacion-candado"
# Etiqueta que cada instancia se asigna con la version del secreto que leyo.
ETIQUETA_INSTANCIA = "finlogix:secret-version"

ESTADOS_VIVOS = ("Pending", "Pending:Wait", "Pending:Proceed", "InService")
ACTIVIDADES_TERMINADAS = ("Successful", "Failed", "Cancelled")

ESPERA_PREVIA_S = 1500  # tope de espera antes del primer cambio al ASG
LIMITE_TOTAL_S = 3600  # tope de toda la propagacion
ARRANQUE_S = 900  # ventana en que una instancia sin etiqueta se considera arrancando
SONDEO_S = 20
MARGEN_S = 120  # tiempo que dejamos para reinvocar antes del limite de Lambda
CANDADO_S = 180
USUARIO_PRUEBA = "finlogix-prueba-secreto"


def cliente(nombre):
    return boto3.client(nombre)


def registrar(evento, **datos):
    print(json.dumps({"evento": evento, **datos}, default=str))


def codigo_error(error):
    return error.response.get("Error", {}).get("Code", "")


def config():
    return {
        "pool": os.environ["USER_POOL_ID"],
        "cliente": os.environ["CLIENT_ID"],
        "asg": os.environ["ASG_NAME"],
        "stack": os.environ["STACK_NAME"],
    }


def handler(event, context):
    if event.get("accion") == "propagar":
        return propagar(event, context)

    arn = event["SecretId"]
    token = event["ClientRequestToken"]
    paso = event["Step"]
    sm = cliente("secretsmanager")

    meta = sm.describe_secret(SecretId=arn)
    if not meta.get("RotationEnabled"):
        raise ValueError("El secreto no tiene la rotacion habilitada")
    etapas = meta["VersionIdsToStages"]
    if token not in etapas:
        raise ValueError(f"La version {token} no esta asociada a ninguna etapa")
    if "AWSCURRENT" in etapas[token]:
        return
    if "AWSPENDING" not in etapas[token]:
        raise ValueError(f"La version {token} no esta en AWSPENDING")

    pasos = {
        "createSecret": crear_secreto,
        "setSecret": fijar_secreto,
        "testSecret": probar_secreto_pendiente,
        "finishSecret": finalizar_secreto,
    }
    if paso not in pasos:
        raise ValueError(f"Paso de rotacion desconocido: {paso}")
    registrar("paso", paso=paso, version=token)
    try:
        pasos[paso](sm, arn, token, context)
    except Exception:
        # Si el secreto nuevo no supera la verificacion, no dejamos rastros:
        # AWSCURRENT y las instancias no se modifican.
        if paso == "testSecret":
            descartar_pendiente(sm, arn, token)
        raise


# ---------------------------------------------------------------------------
# Utilidades de lectura
# ---------------------------------------------------------------------------


def etiquetas_secreto(sm, arn):
    meta = sm.describe_secret(SecretId=arn)
    return {t["Key"]: t["Value"] for t in meta.get("Tags", [])}


def version_actual(sm, arn):
    for version, etapas in sm.describe_secret(SecretId=arn)["VersionIdsToStages"].items():
        if "AWSCURRENT" in etapas:
            return version
    return None


def ids_cognito():
    cfg = config()
    respuesta = cliente("cognito-idp").list_user_pool_client_secrets(
        UserPoolId=cfg["pool"], ClientId=cfg["cliente"]
    )
    return [s["ClientSecretId"] for s in respuesta["ClientSecrets"]]


def obtener_grupo():
    grupos = cliente("autoscaling").describe_auto_scaling_groups(
        AutoScalingGroupNames=[config()["asg"]]
    )["AutoScalingGroups"]
    return grupos[0] if grupos else None


def instancias_vivas(grupo):
    if not grupo:
        return []
    return [i for i in grupo["Instances"] if i["LifecycleState"] in ESTADOS_VIVOS]


def datos_instancias(ids):
    if not ids:
        return {}
    datos = {}
    for identificador in ids:
        try:
            respuesta = cliente("ec2").describe_instances(InstanceIds=[identificador])
        except ClientError as error:
            # Una instancia recien lanzada puede tardar en ser visible.
            if codigo_error(error) != "InvalidInstanceID.NotFound":
                raise
            continue
        for reserva in respuesta["Reservations"]:
            for instancia in reserva["Instances"]:
                etiquetas = {t["Key"]: t["Value"] for t in instancia.get("Tags", [])}
                datos[instancia["InstanceId"]] = {
                    "version": etiquetas.get(ETIQUETA_INSTANCIA),
                    "lanzada": instancia["LaunchTime"],
                    "az": instancia["Placement"]["AvailabilityZone"],
                }
    return datos


def instancias_sin_version(version):
    """Instancias vivas del ASG que no declaran haber leido `version`."""
    vivas = instancias_vivas(obtener_grupo())
    datos = datos_instancias([i["InstanceId"] for i in vivas])
    return [i["InstanceId"] for i in vivas if datos.get(i["InstanceId"], {}).get("version") != version]


# ---------------------------------------------------------------------------
# Verificacion de un secreto contra Cognito
# ---------------------------------------------------------------------------


def secreto_valido(valor):
    """Distingue un secreto valido de uno invalido sin un usuario real.

    Con un usuario inexistente, Cognito valida primero el SECRET_HASH: si es
    incorrecto responde "Unable to verify secret hash"; si es correcto sigue
    y responde "Incorrect username or password".
    """
    cfg = config()
    firma = hmac.new(
        valor.encode(), (USUARIO_PRUEBA + cfg["cliente"]).encode(), hashlib.sha256
    ).digest()
    try:
        cliente("cognito-idp").initiate_auth(
            ClientId=cfg["cliente"],
            AuthFlow="USER_PASSWORD_AUTH",
            AuthParameters={
                "USERNAME": USUARIO_PRUEBA,
                "PASSWORD": secrets.token_urlsafe(16),
                "SECRET_HASH": base64.b64encode(firma).decode(),
            },
        )
    except ClientError as error:
        if codigo_error(error) != "NotAuthorizedException":
            raise
        mensaje = error.response["Error"].get("Message", "")
        if "Unable to verify secret hash" in mensaje:
            return False
        if "Incorrect username or password" in mensaje:
            return True
        raise
    raise RuntimeError("Cognito autentico a un usuario que no deberia existir")


# ---------------------------------------------------------------------------
# Pasos de la rotacion
# ---------------------------------------------------------------------------


def crear_secreto(sm, arn, token, _contexto):
    try:
        sm.get_secret_value(SecretId=arn, VersionId=token, VersionStage="AWSPENDING")
        return
    except ClientError as error:
        if codigo_error(error) != "ResourceNotFoundException":
            raise

    # Un secreto de Cognito sobrante solo se retira si ninguna instancia usa
    # una version distinta de la vigente; de lo contrario no rotamos.
    actual_id = etiquetas_secreto(sm, arn).get(ETIQUETA_ACTUAL)
    if actual_id is not None:
        sobrantes = [i for i in ids_cognito() if i != actual_id]
        if sobrantes:
            sin_version = instancias_sin_version(version_actual(sm, arn))
            if sin_version:
                raise RuntimeError(
                    f"La rotacion anterior no termino de propagarse: {sin_version}"
                )

    sm.put_secret_value(
        SecretId=arn,
        ClientRequestToken=token,
        SecretString=secrets.token_hex(24),
        VersionStages=["AWSPENDING"],
    )


def fijar_secreto(sm, arn, token, _contexto):
    etiquetas = etiquetas_secreto(sm, arn)
    ids = ids_cognito()
    pendiente = etiquetas.get(ETIQUETA_PENDIENTE, ":").split(":")
    if pendiente[0] == token and pendiente[1] in ids:
        return

    actual_id = etiquetas.get(ETIQUETA_ACTUAL)
    if len(ids) >= 2:
        # Cognito admite dos secretos: liberamos el cupo con los sobrantes.
        if actual_id not in ids:
            raise RuntimeError("No se puede identificar el secreto vigente en Cognito")
        cfg = config()
        for sobrante in [i for i in ids if i != actual_id]:
            cliente("cognito-idp").delete_user_pool_client_secret(
                UserPoolId=cfg["pool"], ClientId=cfg["cliente"], ClientSecretId=sobrante
            )
            registrar("secreto_sobrante_eliminado", id=sobrante)

    valor = sm.get_secret_value(SecretId=arn, VersionId=token, VersionStage="AWSPENDING")[
        "SecretString"
    ]
    cfg = config()
    nuevo = cliente("cognito-idp").add_user_pool_client_secret(
        UserPoolId=cfg["pool"], ClientId=cfg["cliente"], ClientSecret=valor
    )["ClientSecretDescriptor"]["ClientSecretId"]
    sm.tag_resource(
        SecretId=arn, Tags=[{"Key": ETIQUETA_PENDIENTE, "Value": f"{token}:{nuevo}"}]
    )
    registrar("secreto_agregado", id=nuevo)


def probar_secreto_pendiente(sm, arn, token, _contexto):
    valor = sm.get_secret_value(SecretId=arn, VersionId=token, VersionStage="AWSPENDING")[
        "SecretString"
    ]
    # Cognito puede tardar unos segundos en aceptar el secreto recien agregado.
    for _intento in range(5):
        if secreto_valido(valor):
            registrar("secreto_nuevo_verificado", version=token)
            return
        time.sleep(3)
    raise ValueError(f"Cognito rechaza el secreto nuevo (version {token})")


def descartar_pendiente(sm, arn, token):
    """Deshace lo que setSecret dejo para una version que no paso testSecret."""
    etiquetas = etiquetas_secreto(sm, arn)
    version, _, secreto_id = etiquetas.get(ETIQUETA_PENDIENTE, "::").partition(":")
    if version == token and secreto_id and secreto_id != etiquetas.get(ETIQUETA_ACTUAL):
        cfg = config()
        try:
            cliente("cognito-idp").delete_user_pool_client_secret(
                UserPoolId=cfg["pool"], ClientId=cfg["cliente"], ClientSecretId=secreto_id
            )
            registrar("secreto_pendiente_eliminado", id=secreto_id)
        except ClientError as error:
            registrar("secreto_pendiente_no_eliminado", id=secreto_id, codigo=codigo_error(error))
    if version == token:
        sm.untag_resource(SecretId=arn, TagKeys=[ETIQUETA_PENDIENTE])
    try:
        sm.update_secret_version_stage(SecretId=arn, VersionStage="AWSPENDING", RemoveFromVersionId=token)
    except ClientError as error:
        registrar("pendiente_no_retirado", version=token, codigo=codigo_error(error))
    registrar("rotacion_revertida", version=token)


def finalizar_secreto(sm, arn, token, contexto):
    actual = version_actual(sm, arn)
    if actual != token:
        sm.update_secret_version_stage(
            SecretId=arn,
            VersionStage="AWSCURRENT",
            MoveToVersionId=token,
            RemoveFromVersionId=actual,
        )

    pendiente = etiquetas_secreto(sm, arn).get(ETIQUETA_PENDIENTE, ":").split(":")
    if pendiente[0] == token:
        sm.tag_resource(SecretId=arn, Tags=[{"Key": ETIQUETA_ACTUAL, "Value": pendiente[1]}])
        sm.untag_resource(SecretId=arn, TagKeys=[ETIQUETA_PENDIENTE])

    reinvocar(
        contexto,
        {
            "accion": "propagar",
            "secreto": arn,
            "version": token,
            "inicio": time.time(),
            "cadena": uuid.uuid4().hex,
        },
    )
    registrar("rotacion_finalizada", version=token)


def reinvocar(contexto, evento):
    cliente("lambda").invoke(
        FunctionName=contexto.invoked_function_arn,
        InvocationType="Event",
        Payload=json.dumps(evento).encode(),
    )


# ---------------------------------------------------------------------------
# Propagacion a las instancias y retiro del secreto anterior
# ---------------------------------------------------------------------------


def tomar_candado(sm, arn, cadena):
    valor = etiquetas_secreto(sm, arn).get(ETIQUETA_CANDADO)
    if valor:
        dueno, marca = valor.split(":")
        if dueno != cadena and time.time() - float(marca) < CANDADO_S:
            return False
    sm.tag_resource(
        SecretId=arn,
        Tags=[{"Key": ETIQUETA_CANDADO, "Value": f"{cadena}:{int(time.time())}"}],
    )
    return True


def liberar_candado(sm, arn):
    sm.untag_resource(SecretId=arn, TagKeys=[ETIQUETA_CANDADO])


def propagar(evento, contexto):
    sm = cliente("secretsmanager")
    arn = evento["secreto"]
    version = evento["version"]
    cadena = evento["cadena"]

    while True:
        if not tomar_candado(sm, arn, cadena):
            registrar("propagacion_duplicada", cadena=cadena)
            return
        if version_actual(sm, arn) != version:
            registrar("propagacion_obsoleta", version=version)
            return liberar_candado(sm, arn)
        if time.time() - evento["inicio"] > LIMITE_TOTAL_S:
            registrar("propagacion_abortada", motivo="tiempo total agotado")
            return liberar_candado(sm, arn)

        resultado = avanzar(evento, version)
        if resultado in ("omitido", "completo"):
            registrar("propagacion_" + resultado, version=version)
            limpiar(sm, arn, version)
            return liberar_candado(sm, arn)
        if resultado.startswith("abortar"):
            registrar("propagacion_abortada", motivo=resultado)
            return liberar_candado(sm, arn)

        if contexto.get_remaining_time_in_millis() / 1000 < MARGEN_S + SONDEO_S:
            return reinvocar(contexto, evento)
        time.sleep(SONDEO_S)


def estado_stack():
    """Motivo si el stack esta mutando, o None."""
    try:
        estado = cliente("cloudformation").describe_stacks(StackName=config()["stack"])["Stacks"][0][
            "StackStatus"
        ]
    except ClientError:
        return None
    return f"stack en {estado}" if estado.endswith("_IN_PROGRESS") else None


def estado_ocupado(vivas):
    """Motivo por el que no tocamos el ASG, o None si esta estable."""
    cfg = config()
    motivo = estado_stack()
    if motivo:
        return motivo
    actividades = cliente("autoscaling").describe_scaling_activities(
        AutoScalingGroupName=cfg["asg"], MaxRecords=20
    )["Activities"]
    if any(a["StatusCode"] not in ACTIVIDADES_TERMINADAS for a in actividades):
        return "actividades en curso en el ASG"
    if any(i["LifecycleState"] != "InService" for i in vivas):
        return "instancias que no estan InService"
    return None


def saludable(instancia_id, grupo):
    elbv2 = cliente("elbv2")
    for destino in grupo.get("TargetGroupARNs", []):
        salud = elbv2.describe_target_health(TargetGroupArn=destino)["TargetHealthDescriptions"]
        if not any(
            d["Target"]["Id"] == instancia_id and d["TargetHealth"]["State"] == "healthy"
            for d in salud
        ):
            return False
    return True


def avanzar(evento, version):
    """Da un paso de la propagacion y devuelve omitido, completo, esperar:* o abortar:*."""
    grupo = obtener_grupo()
    vivas = instancias_vivas(grupo)
    cambiando = evento.get("cambiando", False)
    if not vivas and not cambiando:
        return "omitido"

    datos = datos_instancias([i["InstanceId"] for i in vivas])
    ahora = datetime.now(UTC)
    viejas, arrancando, nuevas = [], [], []
    for instancia in vivas:
        info = datos.get(instancia["InstanceId"])
        if info is None:
            arrancando.append(instancia)
        elif info["version"] == version:
            nuevas.append(instancia)
        elif info["version"] is None and (ahora - info["lanzada"]).total_seconds() < ARRANQUE_S:
            arrancando.append(instancia)
        else:
            viejas.append(instancia)

    asg = cliente("autoscaling")
    nombre = config()["asg"]
    base = grupo["MinSize"]
    vencido = time.time() - evento["inicio"] > ESPERA_PREVIA_S

    def esperar_o_abortar(motivo):
        if not cambiando and vencido:
            return "abortar:" + motivo
        return "esperar:" + motivo

    if arrancando:
        return esperar_o_abortar("instancias arrancando")

    if viejas:
        # Ninguna modificacion del ASG (subir capacidad o terminar una
        # instancia) mientras CloudFormation actualiza el stack o, antes del
        # primer cambio, mientras el ASG tenga actividades en curso.
        motivo = estado_ocupado(vivas) if not cambiando else estado_stack()
        if motivo:
            return esperar_o_abortar(motivo)

    if not viejas:
        if len(vivas) > base and cambiando:
            sobrante = min(vivas, key=lambda i: datos[i["InstanceId"]]["lanzada"])
            asg.terminate_instance_in_auto_scaling_group(
                InstanceId=sobrante["InstanceId"], ShouldDecrementDesiredCapacity=True
            )
            registrar("instancia_retirada", instancia=sobrante["InstanceId"], motivo="sobrante")
            return "esperar:retirando sobrante"
        if any(i["LifecycleState"] != "InService" for i in vivas):
            return esperar_o_abortar("instancias que no estan InService")
        return "completo"

    if len(vivas) <= base:
        if grupo["DesiredCapacity"] > base:
            registrar(
                "capacidad_sin_cambio",
                deseada=grupo["DesiredCapacity"],
                motivo="el reemplazo ya fue solicitado y aun no figura en el grupo",
            )
            return "esperar:reemplazo en lanzamiento"
        if cambiando:
            motivo = estado_ocupado(vivas)
            if motivo:
                return esperar_o_abortar(motivo)
        if grupo["MaxSize"] < base + 1:
            return "abortar:MaxSize insuficiente para lanzar antes de terminar"
        asg.set_desired_capacity(
            AutoScalingGroupName=nombre, DesiredCapacity=base + 1, HonorCooldown=False
        )
        evento["cambiando"] = True
        registrar("capacidad_aumentada", deseada=base + 1, viejas=[i["InstanceId"] for i in viejas])
        return "esperar:lanzando reemplazo"

    listas = [
        i for i in nuevas if i["LifecycleState"] == "InService" and saludable(i["InstanceId"], grupo)
    ]
    if not listas:
        return "esperar:reemplazo aun no esta saludable"
    candidatas = [i for i in viejas if i["LifecycleState"] == "InService"]
    if not candidatas:
        return "esperar:sin instancia vieja en servicio"
    # Retirar una vieja solo si despues quedan al menos `base` instancias sanas;
    # un reemplazo de una ronda anterior no sustituye al de la ronda en curso.
    sanas = [
        i for i in vivas if i["LifecycleState"] == "InService" and saludable(i["InstanceId"], grupo)
    ]
    if len(sanas) <= base:
        return "esperar:reemplazo aun no esta saludable"
    # Retiramos la vieja de la misma AZ que el reemplazo mas reciente para no
    # desbalancear el grupo.
    listas.sort(key=lambda i: datos[i["InstanceId"]]["lanzada"])
    az = datos[listas[-1]["InstanceId"]]["az"]
    elegida = next((i for i in candidatas if datos[i["InstanceId"]]["az"] == az), None)
    if elegida is None:
        # Sin vieja en esa AZ: si retirar otra deja dos instancias nuevas en
        # la misma AZ y ninguna en otra, retiramos la nueva redundante sin
        # reducir la capacidad y dejamos que el ASG relance en la AZ libre.
        elegida = candidatas[0]
        zonas = {datos[i["InstanceId"]]["az"] for i in vivas}
        por_az = {z: [i for i in listas if datos[i["InstanceId"]]["az"] == z] for z in zonas}
        repetida = next((z for z, v in por_az.items() if len(v) >= 2), None)
        if repetida and datos[elegida["InstanceId"]]["az"] != repetida and not por_az.get(
            datos[elegida["InstanceId"]]["az"]
        ):
            sobrante = por_az[repetida][-1]
            asg.terminate_instance_in_auto_scaling_group(
                InstanceId=sobrante["InstanceId"], ShouldDecrementDesiredCapacity=False
            )
            evento["cambiando"] = True
            registrar("instancia_retirada", instancia=sobrante["InstanceId"], motivo="rebalanceo de zonas")
            return "esperar:corrigiendo desbalance de zonas"
    asg.terminate_instance_in_auto_scaling_group(
        InstanceId=elegida["InstanceId"], ShouldDecrementDesiredCapacity=True
    )
    evento["cambiando"] = True
    registrar("instancia_retirada", instancia=elegida["InstanceId"], motivo="secreto anterior")
    return "esperar:retirando instancia vieja"


def limpiar(sm, arn, version):
    """Elimina de Cognito el secreto anterior solo si se cumplen las condiciones."""
    sin_version = instancias_sin_version(version)
    if sin_version:
        registrar(
            "secreto_anterior_conservado",
            motivo="instancias sin la version nueva",
            instancias=sin_version,
        )
        return
    if version_actual(sm, arn) != version:
        registrar("secreto_anterior_conservado", motivo="la version ya no es la vigente")
        return
    valor = sm.get_secret_value(SecretId=arn, VersionId=version)["SecretString"]
    if not secreto_valido(valor):
        registrar("secreto_anterior_conservado", motivo="el secreto nuevo no supero la verificacion")
        return
    actual_id = etiquetas_secreto(sm, arn).get(ETIQUETA_ACTUAL)
    ids = ids_cognito()
    if actual_id not in ids:
        registrar("secreto_anterior_conservado", motivo="no se identifica el secreto vigente")
        return
    cfg = config()
    for sobrante in [i for i in ids if i != actual_id]:
        cliente("cognito-idp").delete_user_pool_client_secret(
            UserPoolId=cfg["pool"], ClientId=cfg["cliente"], ClientSecretId=sobrante
        )
        registrar("secreto_anterior_eliminado", id=sobrante)
