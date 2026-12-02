package liquidaciones

import "context"

// Repositorio da acceso de solo lectura a las liquidaciones. No aplica
// autorización: esa regla vive en el handler que conoce la identidad del
// solicitante.
type Repositorio interface {
	Listar(ctx context.Context) ([]Liquidacion, error)
}
