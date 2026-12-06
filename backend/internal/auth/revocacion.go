package auth

import (
	"context"
	"errors"
	"fmt"

	"github.com/aws/aws-sdk-go-v2/service/cognitoidentityprovider"
	"github.com/aws/aws-sdk-go-v2/service/cognitoidentityprovider/types"
)

// clienteCognitoGetUser es el subconjunto del cliente generado por el SDK
// que usamos; permite probar CognitoRevocador sin llamar a AWS.
type clienteCognitoGetUser interface {
	GetUser(ctx context.Context, params *cognitoidentityprovider.GetUserInput, optFns ...func(*cognitoidentityprovider.Options)) (*cognitoidentityprovider.GetUserOutput, error)
}

// CognitoRevocador implementa Revocador contra Cognito. GetUser, igual que
// InitiateAuth, se autentica con el propio access token y no evalua
// politicas IAM, por lo que el cliente se configura sin credenciales de AWS.
type CognitoRevocador struct {
	Client clienteCognitoGetUser
}

// Vigente llama a GetUser con el access token. Si Cognito lo rechaza
// (NotAuthorizedException, tipico tras un GlobalSignOut) devuelve
// ErrTokenRevocado; ante cualquier otro error devuelve ErrProveedorNoDisponible,
// de modo que el llamador falle cerrado en vez de asumir que el token sigue
// vigente.
func (v *CognitoRevocador) Vigente(ctx context.Context, accessToken string) error {
	_, err := v.Client.GetUser(ctx, &cognitoidentityprovider.GetUserInput{
		AccessToken: &accessToken,
	})
	if err == nil {
		return nil
	}

	var notAuthorized *types.NotAuthorizedException
	if errors.As(err, &notAuthorized) {
		return ErrTokenRevocado
	}

	return fmt.Errorf("%w: %v", ErrProveedorNoDisponible, err)
}
