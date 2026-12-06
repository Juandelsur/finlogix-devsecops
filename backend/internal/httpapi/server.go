package httpapi

import (
	"log/slog"
	"net/http"
	"time"

	"github.com/Juandelsur/finlogix-devsecops/backend/internal/auth"
	"github.com/Juandelsur/finlogix-devsecops/backend/internal/liquidaciones"
)

// API agrupa las dependencias que necesitan los handlers.
type API struct {
	Autenticador auth.Autenticador
	Verificador  auth.Verificador
	Revocador    auth.Revocador
	Repositorio  liquidaciones.Repositorio
	Logger       *slog.Logger
}

// NewRouter registra las rutas de LogixPay-API sobre un http.ServeMux.
func (a *API) NewRouter() http.Handler {
	mux := http.NewServeMux()

	mux.HandleFunc("GET /health", a.handleHealth)
	mux.Handle("POST /api/v1/auth/login", conHeadersAPI(http.HandlerFunc(a.handleLogin)))
	mux.Handle("GET /api/v1/liquidaciones", conHeadersAPI(http.HandlerFunc(a.handleLiquidaciones)))

	return conRequestID(conLogging(a.Logger, mux))
}

// NewServidor construye el http.Server endurecido para LogixPay-API.
func (a *API) NewServidor(addr string) *http.Server {
	return &http.Server{
		Addr:              addr,
		Handler:           a.NewRouter(),
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       10 * time.Second,
		WriteTimeout:      10 * time.Second,
		IdleTimeout:       60 * time.Second,
	}
}
