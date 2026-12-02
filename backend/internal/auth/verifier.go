package auth

import (
	"context"
	"errors"
	"fmt"

	"github.com/golang-jwt/jwt/v5"
)

var errTokenInvalido = errors.New("token invalido")

// JWTVerificador valida tokens de acceso RS256 contra el JWKS de un User
// Pool de Cognito.
type JWTVerificador struct {
	Keyfunc  jwt.Keyfunc
	Issuer   string
	ClientID string
}

// Verificar valida firma, expiración, emisor, tipo de token y client_id del
// token de acceso, y devuelve la identidad asociada.
func (v *JWTVerificador) Verificar(ctx context.Context, token string) (Identidad, error) {
	claims := jwt.MapClaims{}

	_, err := jwt.ParseWithClaims(token, claims, v.Keyfunc, jwt.WithValidMethods([]string{"RS256"}))
	if err != nil {
		return Identidad{}, fmt.Errorf("%w: %v", errTokenInvalido, err)
	}

	issuer, _ := claims.GetIssuer()
	if issuer != v.Issuer {
		return Identidad{}, fmt.Errorf("%w: issuer inesperado", errTokenInvalido)
	}

	if tokenUse, _ := claims["token_use"].(string); tokenUse != "access" {
		return Identidad{}, fmt.Errorf("%w: token_use distinto de access", errTokenInvalido)
	}

	if clientID, _ := claims["client_id"].(string); clientID != v.ClientID {
		return Identidad{}, fmt.Errorf("%w: client_id inesperado", errTokenInvalido)
	}

	username, _ := claims["username"].(string)
	if username == "" {
		return Identidad{}, fmt.Errorf("%w: username ausente", errTokenInvalido)
	}

	return Identidad{
		Username: username,
		Grupos:   gruposDesdeClaim(claims["cognito:groups"]),
	}, nil
}

func gruposDesdeClaim(valor any) []string {
	lista, ok := valor.([]interface{})
	if !ok {
		return nil
	}
	grupos := make([]string, 0, len(lista))
	for _, g := range lista {
		if s, ok := g.(string); ok {
			grupos = append(grupos, s)
		}
	}
	return grupos
}
