package auth

import (
	"context"
	"crypto/rand"
	"crypto/rsa"
	"encoding/base64"
	"encoding/json"
	"math/big"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/MicahParks/keyfunc/v3"
	"github.com/golang-jwt/jwt/v5"
)

const (
	issuerTest   = "https://cognito-idp.us-east-1.amazonaws.com/us-east-1_fake"
	clientIDTest = "client-fake-123"
	kidValida    = "kid-valida"
	kidOtra      = "kid-otra"
)

// jwkDeClave serializa una llave pública RSA como JWK para publicarla en el
// endpoint JWKS de prueba.
func jwkDeClave(kid string, pub *rsa.PublicKey) map[string]string {
	return map[string]string{
		"kty": "RSA",
		"kid": kid,
		"use": "sig",
		"alg": "RS256",
		"n":   base64.RawURLEncoding.EncodeToString(pub.N.Bytes()),
		"e":   base64.RawURLEncoding.EncodeToString(big.NewInt(int64(pub.E)).Bytes()),
	}
}

// servidorJWKS expone, vía httptest.Server, el conjunto de llaves dado.
func servidorJWKS(t *testing.T, claves ...map[string]string) *httptest.Server {
	t.Helper()
	cuerpo, err := json.Marshal(map[string]any{"keys": claves})
	if err != nil {
		t.Fatalf("marshal jwks: %v", err)
	}
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write(cuerpo)
	}))
}

func nuevoVerificadorTest(t *testing.T, srv *httptest.Server) *JWTVerificador {
	t.Helper()
	ctx, cancel := context.WithCancel(context.Background())
	t.Cleanup(cancel)

	kf, err := keyfunc.NewDefaultCtx(ctx, []string{srv.URL})
	if err != nil {
		t.Fatalf("keyfunc.NewDefaultCtx: %v", err)
	}

	return &JWTVerificador{
		Keyfunc:  kf.Keyfunc,
		Issuer:   issuerTest,
		ClientID: clientIDTest,
	}
}

type opcionesToken struct {
	kid      string
	issuer   string
	tokenUse string
	clientID string
	username string
	exp      time.Time
	clave    *rsa.PrivateKey
}

func firmarToken(t *testing.T, o opcionesToken) string {
	t.Helper()
	claims := jwt.MapClaims{
		"iss":            o.issuer,
		"token_use":      o.tokenUse,
		"client_id":      o.clientID,
		"username":       o.username,
		"exp":            o.exp.Unix(),
		"cognito:groups": []string{"auditores"},
	}
	token := jwt.NewWithClaims(jwt.SigningMethodRS256, claims)
	token.Header["kid"] = o.kid

	firmado, err := token.SignedString(o.clave)
	if err != nil {
		t.Fatalf("firmar token: %v", err)
	}
	return firmado
}

func TestJWTVerificador(t *testing.T) {
	clave, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		t.Fatalf("generar llave rsa: %v", err)
	}
	claveOtra, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		t.Fatalf("generar llave rsa otra: %v", err)
	}

	srv := servidorJWKS(t, jwkDeClave(kidValida, &clave.PublicKey))
	t.Cleanup(srv.Close)
	v := nuevoVerificadorTest(t, srv)

	base := opcionesToken{
		kid:      kidValida,
		issuer:   issuerTest,
		tokenUse: "access",
		clientID: clientIDTest,
		username: "transportista01",
		exp:      time.Now().Add(time.Hour),
		clave:    clave,
	}

	casos := []struct {
		nombre  string
		ajustar func(o opcionesToken) opcionesToken
	}{
		{"valido", func(o opcionesToken) opcionesToken { return o }},
	}

	for _, c := range casos {
		t.Run(c.nombre, func(t *testing.T) {
			token := firmarToken(t, c.ajustar(base))
			identidad, err := v.Verificar(context.Background(), token)
			if err != nil {
				t.Fatalf("Verificar() error = %v, se esperaba exito", err)
			}
			if identidad.Username != "transportista01" {
				t.Fatalf("Username = %q, esperado %q", identidad.Username, "transportista01")
			}
			if !identidad.EnGrupo("auditores") {
				t.Fatalf("se esperaba el grupo auditores en %v", identidad.Grupos)
			}
		})
	}

	invalidos := []struct {
		nombre  string
		ajustar func(o opcionesToken) opcionesToken
	}{
		{"expirado", func(o opcionesToken) opcionesToken {
			o.exp = time.Now().Add(-time.Hour)
			return o
		}},
		{"issuer_incorrecto", func(o opcionesToken) opcionesToken {
			o.issuer = "https://issuer-incorrecto.example.com"
			return o
		}},
		{"token_use_id", func(o opcionesToken) opcionesToken {
			o.tokenUse = "id"
			return o
		}},
		{"client_id_distinto", func(o opcionesToken) opcionesToken {
			o.clientID = "otro-client-id"
			return o
		}},
		{"firmado_con_otra_llave", func(o opcionesToken) opcionesToken {
			o.clave = claveOtra
			return o
		}},
	}

	for _, c := range invalidos {
		t.Run(c.nombre, func(t *testing.T) {
			token := firmarToken(t, c.ajustar(base))
			_, err := v.Verificar(context.Background(), token)
			if err == nil {
				t.Fatalf("Verificar() = nil, se esperaba error")
			}
		})
	}
}
