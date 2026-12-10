# Prueba 1 - Parte A: regla insegura SSH 0.0.0.0/0 (push a main)

- Run: https://github.com/Juandelsur/finlogix-devsecops/actions/runs/48543332888
- ID del run: 48543332888
- Commit: 438db3a34095718cc794712455f9413f227e692a
- Hora UTC (push / inicio del run): 2026-12-10T12:13:22Z / 2026-12-10T12:13:24Z
- Resultado: Checkov fallo; Gitleaks aprobo; los jobs Pruebas, Build y escaneo, Publicar y Desplegar quedaron omitidos (skipped).
- Stack `finlogix`: sin eventos nuevos. Ultimo evento antes y despues del run: 2e1f4110-f366-11f1-a68c-0e7cd8b18b3f (2026-12-09T00:19:21Z, UPDATE_COMPLETE).

## Diff del commit (git show)

```diff
commit 438db3a34095718cc794712455f9413f227e692a
Author: Juandelsur
Date:   2026-12-10T09:13:19-03:00

    test(prueba1): regla insegura SSH 0.0.0.0/0 para validar el gate de Checkov

diff --git a/infra/template.yaml b/infra/template.yaml
index 413b359..2d5821e 100644
--- a/infra/template.yaml
+++ b/infra/template.yaml
@@ -238,6 +238,11 @@ Resources:
           ToPort: 8081
           SourceSecurityGroupId: !Ref SgAlb
           Description: Backend, solo desde el ALB
+        - IpProtocol: tcp
+          FromPort: 22
+          ToPort: 22
+          CidrIp: 0.0.0.0/0
+          Description: Prueba 1 - SSH abierto
       SecurityGroupEgress:
         - IpProtocol: tcp
           FromPort: 443
```

## Extracto del log de Checkov

```
Check: CKV_AWS_24: "Ensure no security groups allow ingress from 0.0.0.0:0 to port 22"
	FAILED for resource: AWS::EC2::SecurityGroup.SgApp
	File: /infra/template.yaml:225-254
Passed checks: 44, Failed checks: 1, Skipped checks: 6
##[error]Process completed with exit code 1.
```

Linea de la plantilla con la regla: infra/template.yaml:241-245 (dentro del recurso SgApp, lineas 225-254).
