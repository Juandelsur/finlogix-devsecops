// Package liquidaciones gestiona el acceso a las liquidaciones de los
// transportistas y clientes de FinLogix Austral SpA.
package liquidaciones

// Liquidacion representa una liquidación de pago asociada a una guía de
// despacho.
type Liquidacion struct {
	ID           string `json:"id"`
	Titular      string `json:"titular"`
	GuiaDespacho string `json:"guia_despacho"`
	MontoCLP     int    `json:"monto_clp"`
	Estado       string `json:"estado"`
	Fecha        string `json:"fecha"`
}
