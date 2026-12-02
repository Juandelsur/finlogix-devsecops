package auth

import (
	"context"
	"errors"
	"fmt"

	"github.com/aws/aws-sdk-go-v2/service/cognitoidentityprovider"
	"github.com/aws/aws-sdk-go-v2/service/cognitoidentityprovider/types"
)

// clienteCognito es el subconjunto del cliente generado por el SDK que
// usamos; permite probar CognitoAutenticador sin llamar a AWS.
type clienteCognito interface {
	InitiateAuth(ctx context.Context, params *cognitoidentityprovider.InitiateAuthInput, optFns ...func(*cognitoidentityprovider.Options)) (*cognitoidentityprovider.InitiateAuthOutput, error)
	RespondToAuthChallenge(ctx context.Context, params *cognitoidentityprovider.RespondToAuthChallengeInput, optFns ...func(*cognitoidentityprovider.Options)) (*cognitoidentityprovider.RespondToAuthChallengeOutput, error)
}

// CognitoAutenticador implementa Autenticador contra un User Pool de Amazon
// Cognito. InitiateAuth y RespondToAuthChallenge son operaciones no
// autenticadas de Cognito (no evalúan políticas IAM), por lo que el cliente
// se configura sin credenciales de AWS.
type CognitoAutenticador struct {
	Client       clienteCognito
	ClientID     string
	ClientSecret string
}

// Login ejecuta USER_PASSWORD_AUTH y, si Cognito exige el segundo factor,
// responde el desafío SOFTWARE_TOKEN_MFA con el código recibido.
func (a *CognitoAutenticador) Login(ctx context.Context, usuario, password, codigoMFA string) (TokensResult, error) {
	secretHash := CalcularSecretHash(usuario, a.ClientID, a.ClientSecret)

	initOut, err := a.Client.InitiateAuth(ctx, &cognitoidentityprovider.InitiateAuthInput{
		AuthFlow: types.AuthFlowTypeUserPasswordAuth,
		ClientId: &a.ClientID,
		AuthParameters: map[string]string{
			"USERNAME":    usuario,
			"PASSWORD":    password,
			"SECRET_HASH": secretHash,
		},
	})
	if err != nil {
		return TokensResult{}, clasificarError(err)
	}

	if initOut.AuthenticationResult != nil {
		return tokensDesdeResultado(initOut.AuthenticationResult), nil
	}

	switch initOut.ChallengeName {
	case types.ChallengeNameTypeSoftwareTokenMfa:
		respOut, err := a.Client.RespondToAuthChallenge(ctx, &cognitoidentityprovider.RespondToAuthChallengeInput{
			ChallengeName: types.ChallengeNameTypeSoftwareTokenMfa,
			ClientId:      &a.ClientID,
			Session:       initOut.Session,
			ChallengeResponses: map[string]string{
				"USERNAME":                usuario,
				"SOFTWARE_TOKEN_MFA_CODE": codigoMFA,
				"SECRET_HASH":             secretHash,
			},
		})
		if err != nil {
			return TokensResult{}, clasificarError(err)
		}
		if respOut.AuthenticationResult == nil {
			return TokensResult{}, fmt.Errorf("%w: cognito no devolvio tokens tras el desafio mfa", ErrCognito)
		}
		return tokensDesdeResultado(respOut.AuthenticationResult), nil

	case types.ChallengeNameTypeNewPasswordRequired, types.ChallengeNameTypeMfaSetup:
		return TokensResult{}, ErrConfiguracionPendiente

	default:
		return TokensResult{}, fmt.Errorf("%w: desafio no soportado %q", ErrCognito, initOut.ChallengeName)
	}
}

func tokensDesdeResultado(r *types.AuthenticationResultType) TokensResult {
	return TokensResult{
		AccessToken: strVal(r.AccessToken),
		IDToken:     strVal(r.IdToken),
		ExpiresIn:   r.ExpiresIn,
	}
}

func strVal(s *string) string {
	if s == nil {
		return ""
	}
	return *s
}

func clasificarError(err error) error {
	var notAuthorized *types.NotAuthorizedException
	var userNotFound *types.UserNotFoundException
	var codeMismatch *types.CodeMismatchException
	var expiredCode *types.ExpiredCodeException

	switch {
	case errors.As(err, &notAuthorized),
		errors.As(err, &userNotFound),
		errors.As(err, &codeMismatch),
		errors.As(err, &expiredCode):
		return ErrCredencialesInvalidas
	default:
		return fmt.Errorf("%w: %v", ErrCognito, err)
	}
}
