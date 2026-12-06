package auth

import (
	"context"
	"errors"
	"testing"

	"github.com/aws/aws-sdk-go-v2/service/cognitoidentityprovider"
	"github.com/aws/aws-sdk-go-v2/service/cognitoidentityprovider/types"
)

type fakeClienteGetUser struct {
	out *cognitoidentityprovider.GetUserOutput
	err error

	params *cognitoidentityprovider.GetUserInput
}

func (f *fakeClienteGetUser) GetUser(ctx context.Context, params *cognitoidentityprovider.GetUserInput, optFns ...func(*cognitoidentityprovider.Options)) (*cognitoidentityprovider.GetUserOutput, error) {
	f.params = params
	return f.out, f.err
}

func TestCognitoRevocador_TokenVigente(t *testing.T) {
	fake := &fakeClienteGetUser{out: &cognitoidentityprovider.GetUserOutput{}}
	v := &CognitoRevocador{Client: fake}

	if err := v.Vigente(context.Background(), "access-token-fake"); err != nil {
		t.Fatalf("Vigente() error = %v, se esperaba exito", err)
	}
	if fake.params.AccessToken == nil || *fake.params.AccessToken != "access-token-fake" {
		t.Fatalf("AccessToken enviado a GetUser = %v, esperado access-token-fake", fake.params.AccessToken)
	}
}

func TestCognitoRevocador_TokenRevocado(t *testing.T) {
	fake := &fakeClienteGetUser{err: &types.NotAuthorizedException{}}
	v := &CognitoRevocador{Client: fake}

	err := v.Vigente(context.Background(), "access-token-fake")

	if !errors.Is(err, ErrTokenRevocado) {
		t.Fatalf("Vigente() error = %v, se esperaba ErrTokenRevocado", err)
	}
	if errors.Is(err, ErrProveedorNoDisponible) {
		t.Fatalf("Vigente() error = %v no deberia clasificar tambien como ErrProveedorNoDisponible", err)
	}
}

func TestCognitoRevocador_ProveedorNoDisponible(t *testing.T) {
	fake := &fakeClienteGetUser{err: errors.New("fallo de red hacia cognito")}
	v := &CognitoRevocador{Client: fake}

	err := v.Vigente(context.Background(), "access-token-fake")

	if !errors.Is(err, ErrProveedorNoDisponible) {
		t.Fatalf("Vigente() error = %v, se esperaba ErrProveedorNoDisponible", err)
	}
	if errors.Is(err, ErrTokenRevocado) {
		t.Fatalf("Vigente() error = %v no deberia clasificar tambien como ErrTokenRevocado", err)
	}
}
