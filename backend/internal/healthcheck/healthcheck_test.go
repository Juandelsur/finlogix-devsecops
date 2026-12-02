package healthcheck

import (
	"context"
	"net/http"
	"net/http/httptest"
	"testing"
)

func TestVerificar_Exito(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
	}))
	defer srv.Close()

	if err := Verificar(context.Background(), srv.Client(), srv.URL); err != nil {
		t.Fatalf("Verificar() error = %v, se esperaba exito", err)
	}
}

func TestVerificar_StatusInesperado(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusInternalServerError)
	}))
	defer srv.Close()

	if err := Verificar(context.Background(), srv.Client(), srv.URL); err == nil {
		t.Fatal("Verificar() = nil, se esperaba error por status 500")
	}
}

func TestVerificar_ServidorInalcanzable(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {}))
	url := srv.URL
	srv.Close()

	if err := Verificar(context.Background(), http.DefaultClient, url); err == nil {
		t.Fatal("Verificar() = nil, se esperaba error de conexion")
	}
}
