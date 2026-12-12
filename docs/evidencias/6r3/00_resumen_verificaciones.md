# Iteración 6R-3a — resumen de verificaciones (2026-12-11)

| # | Pregunta | Resultado | Evidencia |
|---|----------|-----------|-----------|
| 1 | ¿Cognito admite más de un secret por app client? | Sí, hasta 2 activos. Add/List/Delete disponibles en AWS CLI 2.43.1; el tercero falla con `LimitExceededException`; el último no se puede borrar. Ambos secretos se aceptan a la vez. Se admite un valor propio (`--client-secret`). | 01, 02, 03 |
| 2 | ¿Lambda con LabRole llama a cognito-idp, secretsmanager y autoscaling? | Sí a cognito-idp (list/add/delete), secretsmanager y autoscaling (describe, SetDesiredCapacity, Terminate). **`StartInstanceRefresh` está denegado por una SCP del Lab.** boto3 1.42.97 del runtime python3.13 incluye las APIs nuevas. | 04, 05 |
| 3 | ¿Rotación de Secrets Manager con Lambda propia? | Sí; se ejecutaron los cuatro pasos (createSecret, setSecret, testSecret, finishSecret). | 04 |
| 4 | ¿Cómo distinguir un secret válido de uno inválido? | `InitiateAuth` con usuario inexistente: secret válido → `Incorrect username or password.`; inválido → `Unable to verify secret hash for client`. | 03 |
| 5 | Deriva: ¿`UpdateUserPoolClient` toca los secretos? | No. Tras eliminar el secreto original, `DescribeUserPoolClient` ya no devuelve un valor utilizable. | 05 |
