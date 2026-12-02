package httpapi

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"log/slog"
	"net/http"
	"time"
)

type ctxKey int

const (
	ctxKeyIdentidad ctxKey = iota
	ctxKeyRequestID
)

// identidadHolder se inyecta en el contexto antes de ejecutar el handler
// para que este pueda registrar el usuario autenticado sin que el middleware
// de logging necesite conocer los detalles de autenticación.
type identidadHolder struct {
	usuario string
}

// marcarUsuarioAutenticado registra el usuario resuelto por el handler para
// que la línea de acceso del request lo incluya.
func marcarUsuarioAutenticado(ctx context.Context, usuario string) {
	if h, ok := ctx.Value(ctxKeyIdentidad).(*identidadHolder); ok {
		h.usuario = usuario
	}
}

func generarRequestID() string {
	b := make([]byte, 16)
	if _, err := rand.Read(b); err != nil {
		return "sin-id"
	}
	return hex.EncodeToString(b)
}

// conRequestID asegura un X-Request-Id (el entrante o uno generado) en la
// petición y en la respuesta.
func conRequestID(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		id := r.Header.Get("X-Request-Id")
		if id == "" {
			id = generarRequestID()
		}
		w.Header().Set("X-Request-Id", id)
		next.ServeHTTP(w, r.WithContext(context.WithValue(r.Context(), ctxKeyRequestID, id)))
	})
}

type statusRecorder struct {
	http.ResponseWriter
	status int
}

func (s *statusRecorder) WriteHeader(status int) {
	s.status = status
	s.ResponseWriter.WriteHeader(status)
}

// conLogging registra, al terminar cada petición, método, ruta, estado,
// duración, request id y el usuario autenticado cuando el handler lo marcó.
func conLogging(logger *slog.Logger, next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		holder := &identidadHolder{}
		ctx := context.WithValue(r.Context(), ctxKeyIdentidad, holder)
		r = r.WithContext(ctx)

		rec := &statusRecorder{ResponseWriter: w, status: http.StatusOK}
		inicio := time.Now()

		next.ServeHTTP(rec, r)

		attrs := []any{
			"metodo", r.Method,
			"ruta", r.URL.Path,
			"estado", rec.status,
			"duracion_ms", time.Since(inicio).Milliseconds(),
			"request_id", r.Context().Value(ctxKeyRequestID),
		}
		if holder.usuario != "" {
			attrs = append(attrs, "usuario", holder.usuario)
		}
		logger.Info("request", attrs...)
	})
}

// conHeadersAPI fija los headers de respuesta propios de las rutas /api/*.
func conHeadersAPI(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		next.ServeHTTP(w, r)
	})
}
