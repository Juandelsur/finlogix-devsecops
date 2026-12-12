"""Pruebas unitarias de la rotacion del client secret de Cognito."""

import os
import unittest
from datetime import datetime, timedelta, UTC
from unittest import mock

from botocore.exceptions import ClientError

os.environ.update(
    USER_POOL_ID="us-east-1_PRUEBA",
    CLIENT_ID="cliente123",
    ASG_NAME="finlogix-asg-app",
    STACK_NAME="finlogix",
)

import rotacion  # noqa: E402

ARN = "arn:aws:secretsmanager:us-east-1:111111111111:secret:finlogix/cognito"
V_ACTUAL = "version-actual"
V_NUEVA = "version-nueva"


def error(codigo, mensaje=""):
    return ClientError({"Error": {"Code": codigo, "Message": mensaje}}, "operacion")


def instancia(identificador, estado="InService"):
    return {"InstanceId": identificador, "LifecycleState": estado}


def descripcion_ec2(version, hace_s=7200, az="us-east-1a"):
    etiquetas = [{"Key": rotacion.ETIQUETA_INSTANCIA, "Value": version}] if version else []
    return {
        "Tags": etiquetas,
        "LaunchTime": datetime.now(UTC) - timedelta(seconds=hace_s),
        "Placement": {"AvailabilityZone": az},
    }


class Base(unittest.TestCase):
    def setUp(self):
        self.servicios = {}
        parche = mock.patch.object(rotacion, "cliente", side_effect=self.obtener)
        parche.start()
        self.addCleanup(parche.stop)
        parche_sleep = mock.patch.object(rotacion.time, "sleep")
        parche_sleep.start()
        self.addCleanup(parche_sleep.stop)
        self.sm = self.obtener("secretsmanager")
        self.cognito = self.obtener("cognito-idp")
        self.asg = self.obtener("autoscaling")
        self.ec2 = self.obtener("ec2")
        self.cfn = self.obtener("cloudformation")
        self.lam = self.obtener("lambda")
        self.elb = self.obtener("elbv2")
        self.etiquetas = {}
        self.etapas = {V_ACTUAL: ["AWSCURRENT"], V_NUEVA: ["AWSPENDING"]}
        self.sm.describe_secret.side_effect = lambda **_: {
            "RotationEnabled": True,
            "VersionIdsToStages": self.etapas,
            "Tags": [{"Key": k, "Value": v} for k, v in self.etiquetas.items()],
        }
        self.sm.tag_resource.side_effect = self.registrar_etiquetas
        self.sm.untag_resource.side_effect = lambda **kw: [
            self.etiquetas.pop(k, None) for k in kw["TagKeys"]
        ]
        self.cfn.describe_stacks.return_value = {"Stacks": [{"StackStatus": "UPDATE_COMPLETE"}]}
        self.asg.describe_scaling_activities.return_value = {"Activities": []}
        self.contexto = mock.Mock(invoked_function_arn="arn:lambda", function_name="f")
        self.contexto.get_remaining_time_in_millis.return_value = 800000

    def registrar_etiquetas(self, **kw):
        # AWS solo admite letras, numeros, espacios y + - = . _ : / @ en
        # claves y valores de etiquetas; un caracter ajeno hace fallar la
        # rotacion en produccion (ocurrio con "|").
        for etiqueta in kw["Tags"]:
            for texto in (etiqueta["Key"], etiqueta["Value"]):
                self.assertRegex(texto, r"^[\w\s+\-=.:/@]*$")
        self.etiquetas.update({t["Key"]: t["Value"] for t in kw["Tags"]})

    def obtener(self, nombre):
        return self.servicios.setdefault(nombre, mock.MagicMock(name=nombre))

    def cognito_con(self, *ids):
        self.cognito.list_user_pool_client_secrets.return_value = {
            "ClientSecrets": [{"ClientSecretId": i} for i in ids]
        }

    def asg_con(self, instancias, minimo=2, maximo=3, destinos=("tg1",), deseada=None):
        self.asg.describe_auto_scaling_groups.return_value = {
            "AutoScalingGroups": [
                {
                    "Instances": instancias,
                    "DesiredCapacity": minimo if deseada is None else deseada,
                    "MinSize": minimo,
                    "MaxSize": maximo,
                    "TargetGroupARNs": list(destinos),
                }
            ]
        }

    def ec2_con(self, mapa):
        def describir(InstanceIds):
            return {
                "Reservations": [
                    {"Instances": [dict(mapa[i], InstanceId=i) for i in InstanceIds if i in mapa]}
                ]
            }

        self.ec2.describe_instances.side_effect = describir

    def secreto_valido_responde(self, valido):
        if valido:
            self.cognito.initiate_auth.side_effect = error(
                "NotAuthorizedException", "Incorrect username or password."
            )
        else:
            self.cognito.initiate_auth.side_effect = error(
                "NotAuthorizedException", "Unable to verify secret hash for client cliente123"
            )

    def evento(self, paso):
        return {"SecretId": ARN, "ClientRequestToken": V_NUEVA, "Step": paso}


class PasoCrear(Base):
    def test_genera_valor_hexadecimal_de_48_caracteres_como_pendiente(self):
        self.sm.get_secret_value.side_effect = error("ResourceNotFoundException")
        rotacion.handler(self.evento("createSecret"), self.contexto)
        argumentos = self.sm.put_secret_value.call_args.kwargs
        self.assertEqual(argumentos["VersionStages"], ["AWSPENDING"])
        self.assertEqual(len(argumentos["SecretString"]), 48)
        int(argumentos["SecretString"], 16)

    def test_es_idempotente_si_la_version_pendiente_ya_existe(self):
        self.sm.get_secret_value.return_value = {"SecretString": "x"}
        rotacion.handler(self.evento("createSecret"), self.contexto)
        self.sm.put_secret_value.assert_not_called()

    def test_rechaza_si_hay_sobrantes_y_una_instancia_usa_otra_version(self):
        self.sm.get_secret_value.side_effect = error("ResourceNotFoundException")
        self.etiquetas[rotacion.ETIQUETA_ACTUAL] = "id-vigente"
        self.cognito_con("id-vigente", "id-previo")
        self.asg_con([instancia("i-1")])
        self.ec2_con({"i-1": descripcion_ec2("otra-version")})
        with self.assertRaises(RuntimeError):
            rotacion.handler(self.evento("createSecret"), self.contexto)
        self.sm.put_secret_value.assert_not_called()

    def test_primera_rotacion_no_exige_instancias_etiquetadas(self):
        self.sm.get_secret_value.side_effect = error("ResourceNotFoundException")
        self.cognito_con("id-original")
        rotacion.handler(self.evento("createSecret"), self.contexto)
        self.sm.put_secret_value.assert_called_once()
        self.asg.describe_auto_scaling_groups.assert_not_called()


class PasoFijar(Base):
    def test_agrega_el_secreto_con_el_valor_pendiente_y_lo_etiqueta(self):
        self.cognito_con("id-original")
        self.sm.get_secret_value.return_value = {"SecretString": "valor-nuevo"}
        self.cognito.add_user_pool_client_secret.return_value = {
            "ClientSecretDescriptor": {"ClientSecretId": "id-nuevo"}
        }
        rotacion.handler(self.evento("setSecret"), self.contexto)
        self.assertEqual(
            self.cognito.add_user_pool_client_secret.call_args.kwargs["ClientSecret"], "valor-nuevo"
        )
        self.assertEqual(self.etiquetas[rotacion.ETIQUETA_PENDIENTE], V_NUEVA + ":id-nuevo")
        self.cognito.delete_user_pool_client_secret.assert_not_called()

    def test_con_dos_secretos_elimina_el_que_no_es_el_vigente(self):
        self.etiquetas[rotacion.ETIQUETA_ACTUAL] = "id-vigente"
        self.cognito_con("id-vigente", "id-sobrante")
        self.sm.get_secret_value.return_value = {"SecretString": "v"}
        self.cognito.add_user_pool_client_secret.return_value = {
            "ClientSecretDescriptor": {"ClientSecretId": "id-nuevo"}
        }
        rotacion.handler(self.evento("setSecret"), self.contexto)
        self.cognito.delete_user_pool_client_secret.assert_called_once_with(
            UserPoolId="us-east-1_PRUEBA", ClientId="cliente123", ClientSecretId="id-sobrante"
        )

    def test_no_elimina_nada_si_no_identifica_el_vigente(self):
        self.cognito_con("a", "b")
        with self.assertRaises(RuntimeError):
            rotacion.handler(self.evento("setSecret"), self.contexto)
        self.cognito.delete_user_pool_client_secret.assert_not_called()

    def test_es_idempotente_si_el_secreto_ya_fue_agregado(self):
        self.etiquetas[rotacion.ETIQUETA_PENDIENTE] = V_NUEVA + ":id-nuevo"
        self.cognito_con("id-vigente", "id-nuevo")
        rotacion.handler(self.evento("setSecret"), self.contexto)
        self.cognito.add_user_pool_client_secret.assert_not_called()


class PasoProbar(Base):
    def test_acepta_un_secreto_que_cognito_reconoce(self):
        self.sm.get_secret_value.return_value = {"SecretString": "bueno"}
        self.secreto_valido_responde(True)
        rotacion.handler(self.evento("testSecret"), self.contexto)

    def test_rechaza_un_secreto_que_cognito_no_reconoce(self):
        self.sm.get_secret_value.return_value = {"SecretString": "malo"}
        self.secreto_valido_responde(False)
        with self.assertRaises(ValueError):
            rotacion.handler(self.evento("testSecret"), self.contexto)

    def test_firma_el_hash_con_usuario_mas_client_id(self):
        self.sm.get_secret_value.return_value = {"SecretString": "bueno"}
        self.secreto_valido_responde(True)
        rotacion.handler(self.evento("testSecret"), self.contexto)
        parametros = self.cognito.initiate_auth.call_args.kwargs["AuthParameters"]
        self.assertEqual(parametros["USERNAME"], rotacion.USUARIO_PRUEBA)
        self.assertTrue(parametros["SECRET_HASH"])


class FallaDeTestSecret(Base):
    def preparar(self):
        self.etiquetas[rotacion.ETIQUETA_ACTUAL] = "id-vigente"
        self.etiquetas[rotacion.ETIQUETA_PENDIENTE] = V_NUEVA + ":id-nuevo"
        self.cognito_con("id-vigente", "id-nuevo")
        self.sm.get_secret_value.return_value = {"SecretString": "malo"}
        self.secreto_valido_responde(False)

    def test_descarta_el_secreto_agregado_y_la_etapa_pendiente_y_relanza_el_error(self):
        self.preparar()
        with self.assertRaises(ValueError):
            rotacion.handler(self.evento("testSecret"), self.contexto)
        self.cognito.delete_user_pool_client_secret.assert_called_once_with(
            UserPoolId="us-east-1_PRUEBA", ClientId="cliente123", ClientSecretId="id-nuevo"
        )
        self.sm.update_secret_version_stage.assert_called_once_with(
            SecretId=ARN, VersionStage="AWSPENDING", RemoveFromVersionId=V_NUEVA
        )
        self.assertNotIn(rotacion.ETIQUETA_PENDIENTE, self.etiquetas)
        self.assertEqual(self.etiquetas[rotacion.ETIQUETA_ACTUAL], "id-vigente")

    def test_nunca_elimina_el_secreto_vigente(self):
        self.preparar()
        self.etiquetas[rotacion.ETIQUETA_PENDIENTE] = V_NUEVA + ":id-vigente"
        with self.assertRaises(ValueError):
            rotacion.handler(self.evento("testSecret"), self.contexto)
        self.cognito.delete_user_pool_client_secret.assert_not_called()

    def test_no_toca_un_secreto_pendiente_de_otra_version(self):
        self.preparar()
        self.etiquetas[rotacion.ETIQUETA_PENDIENTE] = "otra-version:id-ajeno"
        with self.assertRaises(ValueError):
            rotacion.handler(self.evento("testSecret"), self.contexto)
        self.cognito.delete_user_pool_client_secret.assert_not_called()
        self.assertEqual(self.etiquetas[rotacion.ETIQUETA_PENDIENTE], "otra-version:id-ajeno")

    def test_otros_pasos_que_fallan_no_descartan_nada(self):
        self.preparar()
        self.cognito.add_user_pool_client_secret.side_effect = error("InternalErrorException")
        self.sm.get_secret_value.return_value = {"SecretString": "v"}
        self.etiquetas.pop(rotacion.ETIQUETA_PENDIENTE)
        with self.assertRaises(ClientError):
            rotacion.handler(self.evento("setSecret"), self.contexto)
        self.sm.update_secret_version_stage.assert_not_called()


class PasoFinalizar(Base):
    def test_mueve_awscurrent_etiqueta_y_lanza_la_propagacion(self):
        self.etiquetas[rotacion.ETIQUETA_PENDIENTE] = V_NUEVA + ":id-nuevo"
        rotacion.handler(self.evento("finishSecret"), self.contexto)
        self.sm.update_secret_version_stage.assert_called_once_with(
            SecretId=ARN, VersionStage="AWSCURRENT", MoveToVersionId=V_NUEVA, RemoveFromVersionId=V_ACTUAL
        )
        self.assertEqual(self.etiquetas[rotacion.ETIQUETA_ACTUAL], "id-nuevo")
        self.assertNotIn(rotacion.ETIQUETA_PENDIENTE, self.etiquetas)
        self.assertEqual(self.lam.invoke.call_args.kwargs["InvocationType"], "Event")

    def test_ignora_una_version_que_ya_es_vigente(self):
        self.etapas[V_NUEVA] = ["AWSCURRENT"]
        rotacion.handler(self.evento("finishSecret"), self.contexto)
        self.sm.update_secret_version_stage.assert_not_called()
        self.lam.invoke.assert_not_called()


class Propagacion(Base):
    def propagar(self, **extra):
        evento = {
            "accion": "propagar", "secreto": ARN, "version": V_NUEVA,
            "inicio": rotacion.time.time(), "cadena": "c1",
        }
        evento.update(extra)
        self.etapas.clear()
        self.etapas[V_NUEVA] = ["AWSCURRENT"]
        self.etiquetas[rotacion.ETIQUETA_ACTUAL] = "id-nuevo"
        self.sm.get_secret_value.return_value = {"SecretString": "valor"}
        rotacion.handler(evento, self.contexto)

    def test_sin_instancias_omite_la_propagacion_y_retira_el_secreto_anterior(self):
        self.asg.describe_auto_scaling_groups.return_value = {"AutoScalingGroups": []}
        self.cognito_con("id-original", "id-nuevo")
        self.secreto_valido_responde(True)
        self.propagar()
        self.asg.set_desired_capacity.assert_not_called()
        self.cognito.delete_user_pool_client_secret.assert_called_once()
        self.assertEqual(
            self.cognito.delete_user_pool_client_secret.call_args.kwargs["ClientSecretId"], "id-original"
        )

    def test_no_elimina_si_alguna_instancia_no_tiene_la_version_nueva(self):
        # La instancia lleva horas arriba con otra version y el grupo esta
        # completo en su capacidad base: lanzamos el reemplazo, no borramos.
        self.asg_con([instancia("i-1"), instancia("i-2")])
        self.ec2_con({"i-1": descripcion_ec2("vieja"), "i-2": descripcion_ec2("vieja")})
        self.cognito_con("id-original", "id-nuevo")
        self.contexto.get_remaining_time_in_millis.return_value = 1000
        self.propagar()
        self.asg.set_desired_capacity.assert_called_once_with(
            AutoScalingGroupName="finlogix-asg-app", DesiredCapacity=3, HonorCooldown=False
        )
        self.cognito.delete_user_pool_client_secret.assert_not_called()

    def test_con_todas_las_instancias_al_dia_elimina_el_anterior(self):
        self.asg_con([instancia("i-1"), instancia("i-2")])
        self.ec2_con({"i-1": descripcion_ec2(V_NUEVA), "i-2": descripcion_ec2(V_NUEVA)})
        self.cognito_con("id-original", "id-nuevo")
        self.secreto_valido_responde(True)
        self.propagar()
        self.cognito.delete_user_pool_client_secret.assert_called_once()
        self.asg.set_desired_capacity.assert_not_called()

    def test_no_elimina_si_el_secreto_nuevo_no_pasa_la_verificacion(self):
        self.asg_con([instancia("i-1"), instancia("i-2")])
        self.ec2_con({"i-1": descripcion_ec2(V_NUEVA), "i-2": descripcion_ec2(V_NUEVA)})
        self.cognito_con("id-original", "id-nuevo")
        self.secreto_valido_responde(False)
        self.propagar()
        self.cognito.delete_user_pool_client_secret.assert_not_called()

    def test_espera_mientras_el_stack_esta_en_progreso_y_no_toca_el_asg(self):
        self.cfn.describe_stacks.return_value = {"Stacks": [{"StackStatus": "UPDATE_IN_PROGRESS"}]}
        self.asg_con([instancia("i-1"), instancia("i-2")])
        self.ec2_con({"i-1": descripcion_ec2("vieja"), "i-2": descripcion_ec2("vieja")})
        self.contexto.get_remaining_time_in_millis.return_value = 1000
        self.propagar()
        self.asg.set_desired_capacity.assert_not_called()
        self.assertEqual(self.lam.invoke.call_args.kwargs["InvocationType"], "Event")

    def test_aborta_sin_cambiar_el_asg_si_el_stack_no_se_libera_a_tiempo(self):
        self.cfn.describe_stacks.return_value = {"Stacks": [{"StackStatus": "UPDATE_IN_PROGRESS"}]}
        self.asg_con([instancia("i-1"), instancia("i-2")])
        self.ec2_con({"i-1": descripcion_ec2("vieja"), "i-2": descripcion_ec2("vieja")})
        self.propagar(inicio=rotacion.time.time() - rotacion.ESPERA_PREVIA_S - 1)
        self.asg.set_desired_capacity.assert_not_called()
        self.asg.terminate_instance_in_auto_scaling_group.assert_not_called()
        self.cognito.delete_user_pool_client_secret.assert_not_called()

    def test_espera_si_el_asg_tiene_actividades_en_curso(self):
        self.asg.describe_scaling_activities.return_value = {"Activities": [{"StatusCode": "InProgress"}]}
        self.asg_con([instancia("i-1"), instancia("i-2")])
        self.ec2_con({"i-1": descripcion_ec2("vieja"), "i-2": descripcion_ec2("vieja")})
        self.contexto.get_remaining_time_in_millis.return_value = 1000
        self.propagar()
        self.asg.set_desired_capacity.assert_not_called()

    def test_retira_una_vieja_solo_cuando_el_reemplazo_esta_saludable(self):
        self.asg_con([instancia("i-1"), instancia("i-2"), instancia("i-3")])
        self.ec2_con({
            "i-1": descripcion_ec2("vieja", az="us-east-1a"),
            "i-2": descripcion_ec2("vieja", az="us-east-1b"),
            "i-3": descripcion_ec2(V_NUEVA, hace_s=60, az="us-east-1b"),
        })
        self.elb.describe_target_health.return_value = {
            "TargetHealthDescriptions": [
                {"Target": {"Id": i}, "TargetHealth": {"State": "healthy"}} for i in ("i-1", "i-2", "i-3")
            ]
        }
        self.contexto.get_remaining_time_in_millis.return_value = 1000
        self.propagar(cambiando=True)
        self.asg.terminate_instance_in_auto_scaling_group.assert_called_once_with(
            InstanceId="i-2", ShouldDecrementDesiredCapacity=True
        )

    def _dos_nuevas_en_la_misma_zona(self):
        self.asg_con([instancia("i-1"), instancia("i-2"), instancia("i-3")], deseada=3)
        self.ec2_con({
            "i-1": descripcion_ec2(V_NUEVA, hace_s=300, az="us-east-1a"),
            "i-2": descripcion_ec2("vieja", az="us-east-1b"),
            "i-3": descripcion_ec2(V_NUEVA, hace_s=60, az="us-east-1a"),
        })
        self.elb.describe_target_health.return_value = {
            "TargetHealthDescriptions": [
                {"Target": {"Id": i}, "TargetHealth": {"State": "healthy"}} for i in ("i-1", "i-2", "i-3")
            ]
        }
        self.contexto.get_remaining_time_in_millis.return_value = 1000
        self.propagar(cambiando=True)

    def test_no_deja_dos_instancias_en_la_misma_zona_al_retirar_la_vieja(self):
        # Ambos reemplazos cayeron en 1a y la vieja esta en 1b: retirar la
        # vieja dejaria el grupo sin instancia en 1b. Retiramos la nueva
        # redundante, sin reducir la capacidad, para que el ASG relance en 1b.
        self._dos_nuevas_en_la_misma_zona()
        self.asg.terminate_instance_in_auto_scaling_group.assert_called_once_with(
            InstanceId="i-3", ShouldDecrementDesiredCapacity=False
        )

    def test_la_vieja_se_conserva_mientras_se_corrige_el_desbalance(self):
        self._dos_nuevas_en_la_misma_zona()
        terminar = self.asg.terminate_instance_in_auto_scaling_group
        llamadas = [c.kwargs["InstanceId"] for c in terminar.call_args_list]
        self.assertNotIn("i-2", llamadas)

    def test_no_retira_si_quedarian_menos_instancias_sanas_que_la_capacidad_base(self):
        # Ronda 2: el reemplazo de la ronda anterior (i-1) esta sano, pero el
        # de la ronda en curso (i-3) aun no lo esta; retirar i-2 dejaria una
        # sola instancia sana.
        self.asg_con([instancia("i-1"), instancia("i-2"), instancia("i-3")], deseada=3)
        self.ec2_con({
            "i-1": descripcion_ec2(V_NUEVA, hace_s=300, az="us-east-1a"),
            "i-2": descripcion_ec2("vieja", az="us-east-1b"),
            "i-3": descripcion_ec2(V_NUEVA, hace_s=60, az="us-east-1a"),
        })
        self.elb.describe_target_health.return_value = {
            "TargetHealthDescriptions": [
                {"Target": {"Id": "i-1"}, "TargetHealth": {"State": "healthy"}},
                {"Target": {"Id": "i-2"}, "TargetHealth": {"State": "healthy"}},
                {"Target": {"Id": "i-3"}, "TargetHealth": {"State": "initial"}},
            ]
        }
        self.contexto.get_remaining_time_in_millis.return_value = 1000
        self.propagar(cambiando=True)
        self.asg.terminate_instance_in_auto_scaling_group.assert_not_called()

    def test_no_retira_si_el_reemplazo_aun_no_esta_saludable(self):
        self.asg_con([instancia("i-1"), instancia("i-2"), instancia("i-3")])
        self.ec2_con({
            "i-1": descripcion_ec2("vieja"), "i-2": descripcion_ec2("vieja"),
            "i-3": descripcion_ec2(V_NUEVA, hace_s=60),
        })
        self.elb.describe_target_health.return_value = {
            "TargetHealthDescriptions": [{"Target": {"Id": "i-3"}, "TargetHealth": {"State": "initial"}}]
        }
        self.contexto.get_remaining_time_in_millis.return_value = 1000
        self.propagar(cambiando=True)
        self.asg.terminate_instance_in_auto_scaling_group.assert_not_called()

    def test_no_retira_una_vieja_mientras_el_stack_se_actualiza_aunque_haya_un_reemplazo_listo(self):
        self.cfn.describe_stacks.return_value = {"Stacks": [{"StackStatus": "UPDATE_IN_PROGRESS"}]}
        self.asg_con([instancia("i-1"), instancia("i-2"), instancia("i-3")])
        self.ec2_con({
            "i-1": descripcion_ec2("vieja"), "i-2": descripcion_ec2("vieja"),
            "i-3": descripcion_ec2(V_NUEVA, hace_s=60),
        })
        self.elb.describe_target_health.return_value = {
            "TargetHealthDescriptions": [{"Target": {"Id": "i-3"}, "TargetHealth": {"State": "healthy"}}]
        }
        self.contexto.get_remaining_time_in_millis.return_value = 1000
        self.propagar()
        self.asg.terminate_instance_in_auto_scaling_group.assert_not_called()
        self.asg.set_desired_capacity.assert_not_called()
        self.cognito.delete_user_pool_client_secret.assert_not_called()

    def test_instancia_aun_no_visible_en_ec2_se_trata_como_arrancando(self):
        self.asg_con([instancia("i-1"), instancia("i-2")])
        self.ec2.describe_instances.side_effect = error("InvalidInstanceID.NotFound")
        self.contexto.get_remaining_time_in_millis.return_value = 1000
        self.propagar()
        self.asg.set_desired_capacity.assert_not_called()
        self.cognito.delete_user_pool_client_secret.assert_not_called()

    def test_no_repite_set_desired_capacity_si_la_capacidad_ya_esta_aplicada(self):
        # La instancia de reemplazo ya fue solicitada (deseada=3) pero el ASG
        # todavia no la lista: no volvemos a pedir la misma capacidad.
        self.asg_con([instancia("i-1"), instancia("i-2")], deseada=3)
        self.ec2_con({"i-1": descripcion_ec2("vieja"), "i-2": descripcion_ec2("vieja")})
        self.contexto.get_remaining_time_in_millis.return_value = 1000
        with mock.patch.object(rotacion, "registrar") as registro:
            self.propagar(cambiando=True)
        self.asg.set_desired_capacity.assert_not_called()
        self.assertIn("capacidad_sin_cambio", [c.args[0] for c in registro.call_args_list])

    def test_una_cadena_duplicada_no_actua(self):
        self.etiquetas[rotacion.ETIQUETA_CANDADO] = f"otra:{int(rotacion.time.time())}"
        self.asg_con([instancia("i-1"), instancia("i-2")])
        self.propagar()
        self.asg.set_desired_capacity.assert_not_called()


if __name__ == "__main__":
    unittest.main()
