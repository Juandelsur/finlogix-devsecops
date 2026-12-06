package httpapi

import (
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/Juandelsur/finlogix-devsecops/backend/internal/auth"
	"github.com/Juandelsur/finlogix-devsecops/backend/internal/liquidaciones"
)

var liquidacionesDeTest = []liquidaciones.Liquidacion{
	{ID: "liq-001", Titular: "transportista01", GuiaDespacho: "GD-1", MontoCLP: 1000, Estado: "pagada", Fecha: "2026-10-05"},
	{ID: "liq-002", Titular: "cliente01", GuiaDespacho: "GD-2", MontoCLP: 2000, Estado: "pendiente", Fecha: "2026-10-06"},
}

func peticionLiquidaciones(bearer string) *http.Request {
	req := httptest.NewRequest(http.MethodGet, "/api/v1/liquidaciones", nil)
	if bearer != "" {
		req.Header.Set("Authorization", "Bearer "+bearer)
	}
	return req
}

func TestHandleLiquidaciones_SinToken(t *testing.T) {
	api := nuevaAPIDeTest(nil, fakeVerificador{}, fakeRepositorio{liquidaciones: liquidacionesDeTest})
	rec := httptest.NewRecorder()

	api.NewRouter().ServeHTTP(rec, peticionLiquidaciones(""))

	if rec.Code != http.StatusUnauthorized {
		t.Fatalf("status = %d, esperado 401", rec.Code)
	}
}

func TestHandleLiquidaciones_UsuarioNormalVeSoloLasSuyas(t *testing.T) {
	verif := fakeVerificador{identidades: map[string]auth.Identidad{
		"token-transportista": {Username: "transportista01", Grupos: nil},
	}}
	api := nuevaAPIDeTest(nil, verif, fakeRepositorio{liquidaciones: liquidacionesDeTest})
	rec := httptest.NewRecorder()

	api.NewRouter().ServeHTTP(rec, peticionLiquidaciones("token-transportista"))

	if rec.Code != http.StatusOK {
		t.Fatalf("status = %d, esperado 200 (body=%s)", rec.Code, rec.Body.String())
	}

	var got []liquidaciones.Liquidacion
	if err := json.Unmarshal(rec.Body.Bytes(), &got); err != nil {
		t.Fatalf("decode body: %v", err)
	}
	if len(got) != 1 || got[0].Titular != "transportista01" {
		t.Fatalf("resultado inesperado: %+v", got)
	}
}

func TestHandleLiquidaciones_AuditorVeTodas(t *testing.T) {
	verif := fakeVerificador{identidades: map[string]auth.Identidad{
		"token-auditor": {Username: "auditor01", Grupos: []string{"auditores"}},
	}}
	api := nuevaAPIDeTest(nil, verif, fakeRepositorio{liquidaciones: liquidacionesDeTest})
	rec := httptest.NewRecorder()

	api.NewRouter().ServeHTTP(rec, peticionLiquidaciones("token-auditor"))

	if rec.Code != http.StatusOK {
		t.Fatalf("status = %d, esperado 200 (body=%s)", rec.Code, rec.Body.String())
	}

	var got []liquidaciones.Liquidacion
	if err := json.Unmarshal(rec.Body.Bytes(), &got); err != nil {
		t.Fatalf("decode body: %v", err)
	}
	if len(got) != len(liquidacionesDeTest) {
		t.Fatalf("len(got) = %d, esperado %d", len(got), len(liquidacionesDeTest))
	}
}

func TestHandleLiquidaciones_TokenRevocadoEnCognito(t *testing.T) {
	verif := fakeVerificador{identidades: map[string]auth.Identidad{
		"token-revocado": {Username: "transportista01", Grupos: nil},
	}}
	api := nuevaAPIDeTestConRevocador(nil, verif, fakeRepositorio{liquidaciones: liquidacionesDeTest}, fakeRevocador{err: auth.ErrTokenRevocado})
	rec := httptest.NewRecorder()

	api.NewRouter().ServeHTTP(rec, peticionLiquidaciones("token-revocado"))

	if rec.Code != http.StatusUnauthorized {
		t.Fatalf("status = %d, esperado 401", rec.Code)
	}
}

func TestHandleLiquidaciones_CognitoNoDisponible(t *testing.T) {
	verif := fakeVerificador{identidades: map[string]auth.Identidad{
		"token-valido": {Username: "transportista01", Grupos: nil},
	}}
	api := nuevaAPIDeTestConRevocador(nil, verif, fakeRepositorio{liquidaciones: liquidacionesDeTest}, fakeRevocador{err: errors.New("fallo de red hacia cognito")})
	rec := httptest.NewRecorder()

	api.NewRouter().ServeHTTP(rec, peticionLiquidaciones("token-valido"))

	if rec.Code != http.StatusServiceUnavailable {
		t.Fatalf("status = %d, esperado 503", rec.Code)
	}
}
