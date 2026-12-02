package httpapi

import (
	"context"
	"io"
	"log/slog"

	"github.com/Juandelsur/finlogix-devsecops/backend/internal/auth"
	"github.com/Juandelsur/finlogix-devsecops/backend/internal/liquidaciones"
)

func loggerSilencioso() *slog.Logger {
	return slog.New(slog.NewTextHandler(io.Discard, nil))
}

type fakeAutenticador struct {
	tokens auth.TokensResult
	err    error
}

func (f fakeAutenticador) Login(ctx context.Context, usuario, password, codigoMFA string) (auth.TokensResult, error) {
	return f.tokens, f.err
}

type fakeVerificador struct {
	identidades map[string]auth.Identidad
}

func (f fakeVerificador) Verificar(ctx context.Context, token string) (auth.Identidad, error) {
	id, ok := f.identidades[token]
	if !ok {
		return auth.Identidad{}, auth.ErrCredencialesInvalidas
	}
	return id, nil
}

type fakeRepositorio struct {
	liquidaciones []liquidaciones.Liquidacion
}

func (f fakeRepositorio) Listar(ctx context.Context) ([]liquidaciones.Liquidacion, error) {
	return f.liquidaciones, nil
}

func nuevaAPIDeTest(auten auth.Autenticador, verif auth.Verificador, repo liquidaciones.Repositorio) *API {
	return &API{
		Autenticador: auten,
		Verificador:  verif,
		Repositorio:  repo,
		Logger:       loggerSilencioso(),
	}
}
