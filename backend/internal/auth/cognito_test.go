package auth

import (
	"context"
	"errors"
	"testing"

	"github.com/aws/aws-sdk-go-v2/service/cognitoidentityprovider"
	"github.com/aws/aws-sdk-go-v2/service/cognitoidentityprovider/types"
)

type fakeClienteCognito struct {
	initiateOut *cognitoidentityprovider.InitiateAuthOutput
	initiateErr error
	respondOut  *cognitoidentityprovider.RespondToAuthChallengeOutput
	respondErr  error

	initiateParams *cognitoidentityprovider.InitiateAuthInput
	respondParams  *cognitoidentityprovider.RespondToAuthChallengeInput
}

func (f *fakeClienteCognito) InitiateAuth(ctx context.Context, params *cognitoidentityprovider.InitiateAuthInput, optFns ...func(*cognitoidentityprovider.Options)) (*cognitoidentityprovider.InitiateAuthOutput, error) {
	f.initiateParams = params
	return f.initiateOut, f.initiateErr
}

func (f *fakeClienteCognito) RespondToAuthChallenge(ctx context.Context, params *cognitoidentityprovider.RespondToAuthChallengeInput, optFns ...func(*cognitoidentityprovider.Options)) (*cognitoidentityprovider.RespondToAuthChallengeOutput, error) {
	f.respondParams = params
	return f.respondOut, f.respondErr
}

const (
	usuarioTest      = "transportista01"
	passwordTest     = "clave-valida"
	codigoMFATest    = "123456"
	clientIDCognito  = "client-fake-123"
	clientSecretTest = "s3cr3t-fake-client-secret"
)

func TestCognitoAutenticador_LoginConDesafioMFA(t *testing.T) {
	sessionFake := "session-fake"
	fake := &fakeClienteCognito{
		initiateOut: &cognitoidentityprovider.InitiateAuthOutput{
			ChallengeName: types.ChallengeNameTypeSoftwareTokenMfa,
			Session:       &sessionFake,
		},
		respondOut: &cognitoidentityprovider.RespondToAuthChallengeOutput{
			AuthenticationResult: &types.AuthenticationResultType{
				AccessToken: strPtr("access-token-fake"),
				IdToken:     strPtr("id-token-fake"),
				ExpiresIn:   3600,
			},
		},
	}

	a := &CognitoAutenticador{Client: fake, ClientID: clientIDCognito, ClientSecret: clientSecretTest}

	tokens, err := a.Login(context.Background(), usuarioTest, passwordTest, codigoMFATest)
	if err != nil {
		t.Fatalf("Login() error = %v, se esperaba exito", err)
	}
	if tokens.AccessToken != "access-token-fake" || tokens.IDToken != "id-token-fake" || tokens.ExpiresIn != 3600 {
		t.Fatalf("tokens inesperados: %+v", tokens)
	}

	secretHashEsperado := CalcularSecretHash(usuarioTest, clientIDCognito, clientSecretTest)

	if fake.initiateParams.AuthParameters["SECRET_HASH"] != secretHashEsperado {
		t.Fatalf("SECRET_HASH en InitiateAuth = %q, esperado %q", fake.initiateParams.AuthParameters["SECRET_HASH"], secretHashEsperado)
	}
	if fake.respondParams.ChallengeResponses["SECRET_HASH"] != secretHashEsperado {
		t.Fatalf("SECRET_HASH en RespondToAuthChallenge = %q, esperado %q", fake.respondParams.ChallengeResponses["SECRET_HASH"], secretHashEsperado)
	}
	if fake.respondParams.Session == nil || *fake.respondParams.Session != sessionFake {
		t.Fatalf("Session no propagada correctamente: %+v", fake.respondParams.Session)
	}
}

func TestCognitoAutenticador_ErroresDeCredencialesSonGenericos(t *testing.T) {
	causas := []struct {
		nombre string
		err    error
	}{
		{"NotAuthorizedException", &types.NotAuthorizedException{}},
		{"UserNotFoundException", &types.UserNotFoundException{}},
		{"CodeMismatchException", &types.CodeMismatchException{}},
	}

	for _, c := range causas {
		t.Run(c.nombre, func(t *testing.T) {
			fake := &fakeClienteCognito{initiateErr: c.err}
			a := &CognitoAutenticador{Client: fake, ClientID: clientIDCognito, ClientSecret: clientSecretTest}

			_, err := a.Login(context.Background(), usuarioTest, passwordTest, codigoMFATest)

			if !errors.Is(err, ErrCredencialesInvalidas) {
				t.Fatalf("Login() error = %v, se esperaba ErrCredencialesInvalidas", err)
			}
			if errors.Is(err, ErrConfiguracionPendiente) || errors.Is(err, ErrCognito) {
				t.Fatalf("Login() error = %v no deberia clasificar tambien como otra causa", err)
			}
		})
	}
}

func TestCognitoAutenticador_DesafiosDeConfiguracionPendiente(t *testing.T) {
	desafios := []types.ChallengeNameType{
		types.ChallengeNameTypeNewPasswordRequired,
		types.ChallengeNameTypeMfaSetup,
	}

	for _, d := range desafios {
		t.Run(string(d), func(t *testing.T) {
			fake := &fakeClienteCognito{
				initiateOut: &cognitoidentityprovider.InitiateAuthOutput{ChallengeName: d},
			}
			a := &CognitoAutenticador{Client: fake, ClientID: clientIDCognito, ClientSecret: clientSecretTest}

			_, err := a.Login(context.Background(), usuarioTest, passwordTest, codigoMFATest)

			if !errors.Is(err, ErrConfiguracionPendiente) {
				t.Fatalf("Login() error = %v, se esperaba ErrConfiguracionPendiente", err)
			}
		})
	}
}

func TestCognitoAutenticador_ErrorNoMapeadoEsErrCognito(t *testing.T) {
	fake := &fakeClienteCognito{initiateErr: errors.New("fallo interno de cognito")}
	a := &CognitoAutenticador{Client: fake, ClientID: clientIDCognito, ClientSecret: clientSecretTest}

	_, err := a.Login(context.Background(), usuarioTest, passwordTest, codigoMFATest)

	if !errors.Is(err, ErrCognito) {
		t.Fatalf("Login() error = %v, se esperaba ErrCognito", err)
	}
}

func strPtr(s string) *string { return &s }
