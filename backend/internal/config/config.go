// Package config carga y valida la configuración de la API desde variables de entorno.
package config

import (
	"fmt"
	"os"
	"strings"
)

// Config agrupa los parámetros de arranque de la API.
type Config struct {
	Port                string
	AWSRegion           string
	CognitoUserPoolID   string
	CognitoClientID     string
	CognitoClientSecret string
}

// Load lee la configuración desde el entorno. Termina con error si falta
// alguna variable obligatoria; nunca incluye el valor de un secreto en el
// mensaje de error.
func Load() (Config, error) {
	cfg := Config{
		Port:                envOrDefault("PORT", "8080"),
		AWSRegion:           os.Getenv("AWS_REGION"),
		CognitoUserPoolID:   os.Getenv("COGNITO_USER_POOL_ID"),
		CognitoClientID:     os.Getenv("COGNITO_CLIENT_ID"),
		CognitoClientSecret: os.Getenv("COGNITO_CLIENT_SECRET"),
	}

	var faltantes []string
	if cfg.AWSRegion == "" {
		faltantes = append(faltantes, "AWS_REGION")
	}
	if cfg.CognitoUserPoolID == "" {
		faltantes = append(faltantes, "COGNITO_USER_POOL_ID")
	}
	if cfg.CognitoClientID == "" {
		faltantes = append(faltantes, "COGNITO_CLIENT_ID")
	}
	if cfg.CognitoClientSecret == "" {
		faltantes = append(faltantes, "COGNITO_CLIENT_SECRET")
	}

	if len(faltantes) > 0 {
		return Config{}, fmt.Errorf("variables de entorno obligatorias ausentes: %s", strings.Join(faltantes, ", "))
	}

	return cfg, nil
}

func envOrDefault(nombre, valorPorDefecto string) string {
	if v := os.Getenv(nombre); v != "" {
		return v
	}
	return valorPorDefecto
}
