# Prueba 1 - Parte B: secreto simulado en pull request

- Rama: prueba/secreto-simulado (nunca se fusiona)
- Pull request: https://github.com/Juandelsur/finlogix-devsecops/pull/1
- Run: https://github.com/Juandelsur/finlogix-devsecops/actions/runs/48546204717 (ID 48546204717, evento pull_request)
- Hora UTC: push de la rama 2026-12-10T12:29:55Z; PR abierto 2026-12-10T12:30:01Z; inicio del run 2026-12-10T12:30:04Z
- Primer intento (llave de acceso con formato AWS): rechazado por GitHub Push Protection; ver parteB_push_protection.md
- Segundo intento (secreto generico de alta entropia): el push fue aceptado y el run fallo en Gitleaks. Checkov aprobo; Pruebas, Build y escaneo, Publicar y Desplegar quedaron omitidos.

## Extracto del log de Gitleaks (valor redactado por --redact)

```
Finding:     api_key = "REDACTED"
Secret:      REDACTED
RuleID:      generic-api-key
Entropy:     4.684184
File:        config/prueba-secreto.ini
Line:        2
Commit:      3b1a0c1768d7abb784fbc8e13753a6266cb378c5
INF 1 commits scanned.
WRN leaks found: 1
##[warning] Leaks detected, see job summary for details
```
