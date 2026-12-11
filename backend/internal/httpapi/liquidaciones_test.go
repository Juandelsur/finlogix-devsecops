package httpapi

import (
	"bytes"
	"encoding/json"
	"errors"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"strings"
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

func peticionConTitular(bearer, titular string) *http.Request {
	req := peticionLiquidaciones(bearer)
	q := req.URL.Query()
	q.Set("titular", titular)
	req.URL.RawQuery = q.Encode()
	return req
}

func apiConIdentidades() *API {
	verif := fakeVerificador{identidades: map[string]auth.Identidad{
		"token-transportista": {Username: "transportista01", Grupos: []string{"transportistas"}},
		"token-cliente":       {Username: "cliente01", Grupos: []string{"clientes"}},
		"token-auditor":       {Username: "auditor01", Grupos: []string{"auditores"}},
	}}
	return nuevaAPIDeTest(nil, verif, fakeRepositorio{liquidaciones: liquidacionesDeTest})
}

func TestHandleLiquidaciones_Titular(t *testing.T) {
	casos := []struct {
		nombre         string
		token          string
		titular        string
		estado         int
		titularesEsper []string
	}{
		{"transportista pide lo propio", "token-transportista", "transportista01", http.StatusOK, []string{"transportista01"}},
		{"cliente pide lo propio", "token-cliente", "cliente01", http.StatusOK, []string{"cliente01"}},
		{"transportista pide cliente01", "token-transportista", "cliente01", http.StatusForbidden, nil},
		{"cliente pide transportista01", "token-cliente", "transportista01", http.StatusForbidden, nil},
		{"auditor pide cliente01", "token-auditor", "cliente01", http.StatusOK, []string{"cliente01"}},
		{"auditor pide transportista01", "token-auditor", "transportista01", http.StatusOK, []string{"transportista01"}},
		{"auditor pide titular sin liquidaciones", "token-auditor", "nadie", http.StatusOK, []string{}},
	}
	for _, c := range casos {
		t.Run(c.nombre, func(t *testing.T) {
			rec := httptest.NewRecorder()
			apiConIdentidades().NewRouter().ServeHTTP(rec, peticionConTitular(c.token, c.titular))

			if rec.Code != c.estado {
				t.Fatalf("status = %d, esperado %d (body=%s)", rec.Code, c.estado, rec.Body.String())
			}
			if c.estado == http.StatusForbidden {
				var e map[string]string
				if err := json.Unmarshal(rec.Body.Bytes(), &e); err != nil || e["error"] != "acceso_denegado" {
					t.Fatalf("body = %s, esperado {\"error\":\"acceso_denegado\"}", rec.Body.String())
				}
				return
			}
			var got []liquidaciones.Liquidacion
			if err := json.Unmarshal(rec.Body.Bytes(), &got); err != nil {
				t.Fatalf("decode body: %v", err)
			}
			if len(got) != len(c.titularesEsper) {
				t.Fatalf("len(got) = %d, esperado %d", len(got), len(c.titularesEsper))
			}
			for _, l := range got {
				if l.Titular != c.titularesEsper[0] {
					t.Fatalf("titular inesperado %q", l.Titular)
				}
			}
		})
	}
}

func TestHandleLiquidaciones_TitularVacioEquivaleASinTitular(t *testing.T) {
	rec := httptest.NewRecorder()
	apiConIdentidades().NewRouter().ServeHTTP(rec, peticionConTitular("token-transportista", ""))

	var got []liquidaciones.Liquidacion
	if rec.Code != http.StatusOK || json.Unmarshal(rec.Body.Bytes(), &got) != nil || len(got) != 1 {
		t.Fatalf("status = %d, body = %s", rec.Code, rec.Body.String())
	}
}

func TestHandleLiquidaciones_Rechazo403SeRegistraSinToken(t *testing.T) {
	var buf bytes.Buffer
	api := apiConIdentidades()
	api.Logger = slog.New(slog.NewTextHandler(&buf, nil))
	rec := httptest.NewRecorder()

	api.NewRouter().ServeHTTP(rec, peticionConTitular("token-cliente", "transportista01"))

	if rec.Code != http.StatusForbidden {
		t.Fatalf("status = %d, esperado 403", rec.Code)
	}
	log := buf.String()
	for _, esperado := range []string{"acceso_denegado", "solicitante=cliente01", "clientes", "titular_solicitado=transportista01"} {
		if !strings.Contains(log, esperado) {
			t.Errorf("el registro no contiene %q: %s", esperado, log)
		}
	}
	if strings.Contains(log, "token-cliente") {
		t.Errorf("el registro contiene el token: %s", log)
	}
}
