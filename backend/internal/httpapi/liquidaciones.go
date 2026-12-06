package httpapi

import (
	"errors"
	"net/http"
	"strings"

	"github.com/Juandelsur/finlogix-devsecops/backend/internal/auth"
	"github.com/Juandelsur/finlogix-devsecops/backend/internal/liquidaciones"
)

const grupoAuditores = "auditores"

func (a *API) handleLiquidaciones(w http.ResponseWriter, r *http.Request) {
	token, ok := extraerBearer(r)
	if !ok {
		writeError(w, http.StatusUnauthorized, "token de acceso ausente o inválido")
		return
	}

	identidad, err := a.Verificador.Verificar(r.Context(), token)
	if err != nil {
		writeError(w, http.StatusUnauthorized, "token de acceso ausente o inválido")
		return
	}

	if err := a.Revocador.Vigente(r.Context(), token); err != nil {
		if errors.Is(err, auth.ErrTokenRevocado) {
			writeError(w, http.StatusUnauthorized, "token de acceso ausente o inválido")
			return
		}
		// Fallamos cerrado: si no podemos confirmar con Cognito que el token
		// sigue vigente, no asumimos autorizacion.
		a.Logger.ErrorContext(r.Context(), "no fue posible confirmar la vigencia del token", "detalle", err.Error())
		writeError(w, http.StatusServiceUnavailable, "servicio temporalmente no disponible")
		return
	}

	marcarUsuarioAutenticado(r.Context(), identidad.Username)

	todas, err := a.Repositorio.Listar(r.Context())
	if err != nil {
		writeError(w, http.StatusBadGateway, "no fue posible obtener las liquidaciones")
		return
	}

	resultado := todas
	if !identidad.EnGrupo(grupoAuditores) {
		resultado = filtrarPorTitular(todas, identidad.Username)
	}

	writeJSON(w, http.StatusOK, resultado)
}

func filtrarPorTitular(liqs []liquidaciones.Liquidacion, titular string) []liquidaciones.Liquidacion {
	propias := make([]liquidaciones.Liquidacion, 0, len(liqs))
	for _, l := range liqs {
		if l.Titular == titular {
			propias = append(propias, l)
		}
	}
	return propias
}

func extraerBearer(r *http.Request) (string, bool) {
	const prefijo = "Bearer "
	h := r.Header.Get("Authorization")
	if !strings.HasPrefix(h, prefijo) {
		return "", false
	}
	token := strings.TrimPrefix(h, prefijo)
	if token == "" {
		return "", false
	}
	return token, true
}
