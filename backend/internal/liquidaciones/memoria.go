package liquidaciones

import "context"

// EnMemoria es un Repositorio con datos ficticios fijos, suficiente mientras
// no exista una base de datos real.
type EnMemoria struct{}

func (EnMemoria) Listar(ctx context.Context) ([]Liquidacion, error) {
	return []Liquidacion{
		{ID: "liq-001", Titular: "transportista01", GuiaDespacho: "GD-10234", MontoCLP: 185000, Estado: "pagada", Fecha: "2026-10-05"},
		{ID: "liq-002", Titular: "transportista01", GuiaDespacho: "GD-10257", MontoCLP: 92500, Estado: "pendiente", Fecha: "2026-10-12"},
		{ID: "liq-003", Titular: "transportista01", GuiaDespacho: "GD-10298", MontoCLP: 210300, Estado: "pagada", Fecha: "2026-10-20"},
		{ID: "liq-004", Titular: "cliente01", GuiaDespacho: "GD-11045", MontoCLP: 58000, Estado: "pagada", Fecha: "2026-11-02"},
		{ID: "liq-005", Titular: "cliente01", GuiaDespacho: "GD-11080", MontoCLP: 134200, Estado: "pendiente", Fecha: "2026-11-15"},
		{ID: "liq-006", Titular: "cliente01", GuiaDespacho: "GD-11122", MontoCLP: 76900, Estado: "rechazada", Fecha: "2026-11-27"},
	}, nil
}
