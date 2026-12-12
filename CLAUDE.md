# FinLogix Austral SpA — LogixPortal / LogixPay-API

Proyecto académico (TI3062, Unidad 4, INACAP). Rediseño seguro de la plataforma de FinLogix Austral SpA en AWS con Infraestructura como Código y flujo DevSecOps. Entrega: 15 de diciembre de 2026.

## Arquitectura objetivo
- Frontend (LogixPortal): sitio estático servido por Nginx no-root en contenedor.
- Backend (LogixPay-API): API REST en Go, imagen final distroless nonroot. Rutas: GET /health, POST /api/v1/auth/login, GET /api/v1/liquidaciones (protegida).
- AWS CloudFormation, en tres stacks: `finlogix-base` (permanente — bucket versionado y cifrado con el código de las Lambda), `finlogix-auditoria` (permanente — bucket y trail de CloudTrail, sobrevive cuando se recrea el stack de la aplicación) y `finlogix` (la aplicación — VPC 10.20.0.0/16 en us-east-1a y us-east-1b, ALB público con /→frontend y /api/*,/health→backend, 2 instancias EC2 ejecutando ambos contenedores, Security Groups encadenados, Amazon Cognito, buckets S3 de artefactos y de logs). Las credenciales de Cognito se guardan en **Secrets Manager** (CloudFormation no admite crear parámetros SSM de tipo `SecureString`, solo `String`; por eso no se usó SSM Parameter Store para esto). Las instancias no tienen acceso SSH: se operan con **SSM Run Command**.
- GitHub Actions: Gitleaks, Checkov y Trivy (severidad CRITICAL) como gates obligatorios antes del despliegue.

## Restricciones del entorno (AWS Academy Learner Lab)
- Región us-east-1. No es posible crear roles IAM ni identity providers: las instancias usan el LabInstanceProfile (LabRole) existente. El trust policy de LabRole permite que se asuma a sí mismo, lo que se usa para acotar permisos puntuales (p. ej. leer un secreto) con `sts:AssumeRole --policy`, sin crear ningún rol nuevo.
- La identidad de los usuarios de la plataforma se gestiona con Amazon Cognito (User Pool con MFA TOTP obligatorio), no con usuarios IAM.
- GitHub Actions usa las credenciales temporales del Lab como secretos del repositorio (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_SESSION_TOKEN); se renuevan en cada sesión.
- Desarrollo local en Mac M1 (arm64); considerar la arquitectura de destino al construir imágenes.

## Reglas
- Ninguna credencial, llave o cadena de conexión en código, Dockerfile, plantillas, workflows ni historial de git. El repositorio es público.
- Toda la infraestructura se define en CloudFormation; no se documentan cambios manuales en consola.
- Dependencias mínimas; preferir la biblioteca estándar de Go.
- Comentarios en el código: breves, formales y en primera persona plural ("validamos", "restringimos"), sin tono didáctico ni explicaciones obvias.
- Se trabaja por iteraciones. No adelantar trabajo de iteraciones futuras. Al cerrar cada iteración: resumen de cambios y comandos para verificarla.

## Iteraciones
0. Estructura del repositorio y CLAUDE.md
1. API en Go (backend)
2. Frontend, Dockerfiles y docker compose local
3. Pipeline con los tres security gates
4. Plantilla CloudFormation
5. Despliegue desde el pipeline (5a: actualización gradual del ASG sin hueco de capacidad; 5b: job `desplegar` con aprobación manual del environment `produccion`, completo)
6. Pruebas de validación y evidencias (incluye 6R-3: rotación automática del client secret de Cognito con Lambda propia; 3b implementación y pruebas 1 a 3, 3c pruebas 4 a 6)

## Proyecto de referencia
Existe un proyecto previo con patrones resueltos para este mismo entorno en /Users/juanmunoz/Herd/sca-it (Terraform + GitHub Actions + ALB + LabInstanceProfile + GHCR + renovación de credenciales del Lab). Se consulta solo como referencia de patrones cuando una iteración lo requiera; aquí la infraestructura se escribe en CloudFormation y no se copia código directamente.
