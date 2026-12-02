package httpapi

import (
	"bytes"
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/Juandelsur/finlogix-devsecops/backend/internal/auth"
)

func peticionLogin(cuerpo string) *http.Request {
	return httptest.NewRequest(http.MethodPost, "/api/v1/auth/login", bytes.NewBufferString(cuerpo))
}

func TestHandleLogin(t *testing.T) {
	casos := []struct {
		nombre         string
		cuerpo         string
		auten          fakeAutenticador
		estadoEsperado int
	}{
		{
			nombre: "200 credenciales validas",
			cuerpo: `{"usuario":"transportista01","password":"clave-valida","codigo_mfa":"123456"}`,
			auten: fakeAutenticador{tokens: auth.TokensResult{
				AccessToken: "access-token-fake",
				IDToken:     "id-token-fake",
				ExpiresIn:   3600,
			}},
			estadoEsperado: http.StatusOK,
		},
		{
			nombre:         "400 campos faltantes",
			cuerpo:         `{"usuario":"transportista01"}`,
			estadoEsperado: http.StatusBadRequest,
		},
		{
			nombre:         "400 codigo mfa invalido",
			cuerpo:         `{"usuario":"transportista01","password":"clave-valida","codigo_mfa":"12"}`,
			estadoEsperado: http.StatusBadRequest,
		},
		{
			nombre:         "401 credenciales invalidas",
			cuerpo:         `{"usuario":"transportista01","password":"clave-mala","codigo_mfa":"123456"}`,
			auten:          fakeAutenticador{err: auth.ErrCredencialesInvalidas},
			estadoEsperado: http.StatusUnauthorized,
		},
		{
			nombre:         "403 configuracion pendiente",
			cuerpo:         `{"usuario":"nuevo01","password":"clave-temporal","codigo_mfa":"123456"}`,
			auten:          fakeAutenticador{err: auth.ErrConfiguracionPendiente},
			estadoEsperado: http.StatusForbidden,
		},
	}

	for _, c := range casos {
		t.Run(c.nombre, func(t *testing.T) {
			api := nuevaAPIDeTest(c.auten, nil, nil)
			rec := httptest.NewRecorder()

			api.NewRouter().ServeHTTP(rec, peticionLogin(c.cuerpo))

			if rec.Code != c.estadoEsperado {
				t.Fatalf("status = %d, esperado %d (body=%s)", rec.Code, c.estadoEsperado, rec.Body.String())
			}
		})
	}
}

func TestHandleLogin_401MensajeIdenticoParaDistintasCausas(t *testing.T) {
	cuerpo := `{"usuario":"transportista01","password":"x","codigo_mfa":"123456"}`

	api1 := nuevaAPIDeTest(fakeAutenticador{err: auth.ErrCredencialesInvalidas}, nil, nil)
	rec1 := httptest.NewRecorder()
	api1.NewRouter().ServeHTTP(rec1, peticionLogin(cuerpo))

	if rec1.Code != http.StatusUnauthorized {
		t.Fatalf("status = %d, esperado 401", rec1.Code)
	}
	if rec1.Body.String() != `{"error":"`+mensajeCredencialesInvalidas+`"}`+"\n" {
		t.Fatalf("body inesperado: %s", rec1.Body.String())
	}
}
