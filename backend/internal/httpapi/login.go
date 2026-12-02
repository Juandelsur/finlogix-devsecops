package httpapi

import (
	"encoding/json"
	"errors"
	"net/http"
	"regexp"

	"github.com/Juandelsur/finlogix-devsecops/backend/internal/auth"
)

const maxCuerpoLogin = 1 << 20 // 1 MB

var codigoMFAValido = regexp.MustCompile(`^\d{6}$`)

type loginRequest struct {
	Usuario   string `json:"usuario"`
	Password  string `json:"password"`
	CodigoMFA string `json:"codigo_mfa"`
}

type loginResponse struct {
	AccessToken string `json:"access_token"`
	IDToken     string `json:"id_token"`
	ExpiresIn   int32  `json:"expires_in"`
	TokenType   string `json:"token_type"`
}

const mensajeCredencialesInvalidas = "usuario, contraseña o código de verificación incorrectos"

func (a *API) handleLogin(w http.ResponseWriter, r *http.Request) {
	r.Body = http.MaxBytesReader(w, r.Body, maxCuerpoLogin)

	var req loginRequest
	dec := json.NewDecoder(r.Body)
	dec.DisallowUnknownFields()
	if err := dec.Decode(&req); err != nil {
		writeError(w, http.StatusBadRequest, "cuerpo de la petición inválido")
		return
	}

	if req.Usuario == "" || req.Password == "" || !codigoMFAValido.MatchString(req.CodigoMFA) {
		writeError(w, http.StatusBadRequest, "faltan campos obligatorios o el codigo_mfa no tiene 6 dígitos")
		return
	}

	tokens, err := a.Autenticador.Login(r.Context(), req.Usuario, req.Password, req.CodigoMFA)
	if err != nil {
		a.registrarLoginFallido(r, req.Usuario, err)

		switch {
		case errors.Is(err, auth.ErrCredencialesInvalidas):
			writeError(w, http.StatusUnauthorized, mensajeCredencialesInvalidas)
		case errors.Is(err, auth.ErrConfiguracionPendiente):
			writeError(w, http.StatusForbidden, "configuracion_de_cuenta_pendiente")
		default:
			writeError(w, http.StatusBadGateway, "no fue posible completar la autenticación")
		}
		return
	}

	marcarUsuarioAutenticado(r.Context(), req.Usuario)

	writeJSON(w, http.StatusOK, loginResponse{
		AccessToken: tokens.AccessToken,
		IDToken:     tokens.IDToken,
		ExpiresIn:   tokens.ExpiresIn,
		TokenType:   "Bearer",
	})
}

// registrarLoginFallido deja constancia del intento fallido sin filtrar el
// detalle específico de Cognito ni dato sensible alguno.
func (a *API) registrarLoginFallido(r *http.Request, usuario string, err error) {
	switch {
	case errors.Is(err, auth.ErrCredencialesInvalidas):
		a.Logger.WarnContext(r.Context(), "intento de login fallido", "usuario", usuario, "motivo", "autenticacion_fallida")
	case errors.Is(err, auth.ErrConfiguracionPendiente):
		a.Logger.WarnContext(r.Context(), "intento de login fallido", "usuario", usuario, "motivo", "configuracion_pendiente")
	default:
		a.Logger.ErrorContext(r.Context(), "error inesperado en login", "usuario", usuario, "motivo", "error_proveedor_identidad", "detalle", err.Error())
	}
}
