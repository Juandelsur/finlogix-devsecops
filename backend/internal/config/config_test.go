package config

import (
	"strings"
	"testing"
)

func fijarEntornoCompleto(t *testing.T) {
	t.Helper()
	t.Setenv("PORT", "9090")
	t.Setenv("AWS_REGION", "us-east-1")
	t.Setenv("COGNITO_USER_POOL_ID", "us-east-1_fake")
	t.Setenv("COGNITO_CLIENT_ID", "client-fake")
	t.Setenv("COGNITO_CLIENT_SECRET", "secreto-fake")
}

func TestLoad_FallaSiFaltaVariableObligatoria(t *testing.T) {
	obligatorias := []string{"AWS_REGION", "COGNITO_USER_POOL_ID", "COGNITO_CLIENT_ID", "COGNITO_CLIENT_SECRET"}

	for _, faltante := range obligatorias {
		t.Run(faltante, func(t *testing.T) {
			fijarEntornoCompleto(t)
			t.Setenv(faltante, "")

			_, err := Load()
			if err == nil {
				t.Fatalf("Load() = nil, se esperaba error por %s ausente", faltante)
			}
			if !strings.Contains(err.Error(), faltante) {
				t.Fatalf("error = %q, se esperaba que mencionara %s", err.Error(), faltante)
			}
		})
	}
}

func TestLoad_PortPorDefecto(t *testing.T) {
	fijarEntornoCompleto(t)
	t.Setenv("PORT", "")

	cfg, err := Load()
	if err != nil {
		t.Fatalf("Load() error = %v, se esperaba exito", err)
	}
	if cfg.Port != "8080" {
		t.Fatalf("Port = %q, esperado 8080", cfg.Port)
	}
}

func TestLoad_NuncaExponeElSecretoEnElError(t *testing.T) {
	const secretoDistintivo = "este-valor-nunca-deberia-aparecer-en-el-error"

	fijarEntornoCompleto(t)
	t.Setenv("COGNITO_CLIENT_SECRET", secretoDistintivo)
	t.Setenv("AWS_REGION", "") // provocamos el error faltando otra variable

	_, err := Load()
	if err == nil {
		t.Fatalf("Load() = nil, se esperaba error por AWS_REGION ausente")
	}
	if strings.Contains(err.Error(), secretoDistintivo) {
		t.Fatalf("el error expone el valor del secreto: %q", err.Error())
	}
}

func TestLoad_CaminoFeliz(t *testing.T) {
	fijarEntornoCompleto(t)

	cfg, err := Load()
	if err != nil {
		t.Fatalf("Load() error = %v, se esperaba exito", err)
	}

	esperado := Config{
		Port:                "9090",
		AWSRegion:           "us-east-1",
		CognitoUserPoolID:   "us-east-1_fake",
		CognitoClientID:     "client-fake",
		CognitoClientSecret: "secreto-fake",
	}
	if cfg != esperado {
		t.Fatalf("Load() = %+v, esperado %+v", cfg, esperado)
	}
}
