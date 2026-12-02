// Package auth encapsula la autenticación de usuarios contra Cognito y la
// verificación de tokens de acceso.
package auth

import (
	"context"
	"errors"
)

// Credenciales invariantes, configuración pendiente y errores inesperados se
// distinguen como sentinelas para que los handlers decidan el código HTTP sin
// conocer detalles de Cognito.
var (
	ErrCredencialesInvalidas  = errors.New("credenciales invalidas")
	ErrConfiguracionPendiente = errors.New("configuracion de cuenta pendiente")
	ErrCognito                = errors.New("error inesperado del proveedor de identidad")
)

// TokensResult son los tokens devueltos tras un login exitoso. No incluimos
// refresh token: la API no lo expone a los clientes.
type TokensResult struct {
	AccessToken string
	IDToken     string
	ExpiresIn   int32
}

// Autenticador valida credenciales y el código MFA contra el proveedor de
// identidad configurado.
type Autenticador interface {
	Login(ctx context.Context, usuario, password, codigoMFA string) (TokensResult, error)
}

// Identidad resuelta a partir de un token de acceso válido.
type Identidad struct {
	Username string
	Grupos   []string
}

// EnGrupo indica si la identidad pertenece al grupo dado.
func (i Identidad) EnGrupo(grupo string) bool {
	for _, g := range i.Grupos {
		if g == grupo {
			return true
		}
	}
	return false
}

// Verificador resuelve la identidad asociada a un token de acceso.
type Verificador interface {
	Verificar(ctx context.Context, token string) (Identidad, error)
}
