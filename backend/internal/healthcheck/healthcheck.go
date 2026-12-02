// Package healthcheck implementa la verificación de salud que el propio
// binario ejecuta desde el HEALTHCHECK del contenedor (distroless no tiene
// curl ni wget).
package healthcheck

import (
	"context"
	"fmt"
	"net/http"
)

// Verificar hace un GET a url y falla si la petición no puede completarse o
// si el status no es 200.
func Verificar(ctx context.Context, client *http.Client, url string) error {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, url, nil)
	if err != nil {
		return fmt.Errorf("construir peticion: %w", err)
	}

	resp, err := client.Do(req)
	if err != nil {
		return fmt.Errorf("ejecutar peticion: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("status inesperado: %d", resp.StatusCode)
	}
	return nil
}
