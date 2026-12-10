# Prueba 1 - Parte B: rechazo de GitHub Push Protection

- Hora UTC del intento de push: 2026-12-10T12:29:39Z
- Rama: prueba/secreto-simulado (credencial inventada con formato de llave de acceso de AWS)
- Resultado: push rechazado (GH013). No se utilizo ninguna de las URL de desbloqueo. Los valores del secreto no se reproducen.

## Mensaje completo de GitHub

```
remote: error: GH013: Repository rule violations found for refs/heads/prueba/secreto-simulado.
remote:
remote: - GITHUB PUSH PROTECTION
remote:   -----------------------------------------
remote:     Resolve the following violations before pushing again
remote:
remote:     - Push cannot contain secrets
remote:
remote:      (?) Learn how to resolve a blocked push
remote:      https://docs.github.com/code-security/secret-scanning/working-with-secret-scanning-and-push-protection/working-with-push-protection-from-the-command-line#resolving-a-blocked-push
remote:
remote:       -- Amazon AWS Access Key ID --------------------------
remote:        locations:
remote:          - commit: 49c7d9870e6401d2b46ae73f72cc35016c21deb0
remote:            path: config/prueba-secreto.ini:2
remote:        (?) To push, remove secret from commit(s) or follow this URL to allow the secret.
remote:        https://github.com/Juandelsur/finlogix-devsecops/security/secret-scanning/unblock-secret/<token omitido>
remote:
remote:       -- Amazon AWS Secret Access Key --------------------------
remote:        locations:
remote:          - commit: 49c7d9870e6401d2b46ae73f72cc35016c21deb0
remote:            path: config/prueba-secreto.ini:3
remote:        (?) To push, remove secret from commit(s) or follow this URL to allow the secret.
remote:        https://github.com/Juandelsur/finlogix-devsecops/security/secret-scanning/unblock-secret/<token omitido>
To github.com:Juandelsur/finlogix-devsecops.git
 ! [remote rejected] prueba/secreto-simulado -> prueba/secreto-simulado (error: GH013: Repository rule violations found for refs/heads/prueba/secreto-simulado.)
error: failed to push some refs to 'github.com:Juandelsur/finlogix-devsecops.git'
```

Nota: se omitieron los tokens de las URL de desbloqueo (de un solo uso); el resto del texto es el original, con las lineas de guiones y saltos de linea normalizados.
