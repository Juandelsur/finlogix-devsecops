package auth

import (
	"crypto/hmac"
	"crypto/sha256"
	"encoding/base64"
)

// CalcularSecretHash reproduce el SECRET_HASH que Cognito exige cuando el app
// client tiene client secret: HMAC-SHA256 sobre usuario+clientID, con el
// client secret como clave, codificado en Base64 estándar.
func CalcularSecretHash(usuario, clientID, clientSecret string) string {
	mac := hmac.New(sha256.New, []byte(clientSecret))
	mac.Write([]byte(usuario + clientID))
	return base64.StdEncoding.EncodeToString(mac.Sum(nil))
}
