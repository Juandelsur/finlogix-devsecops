package auth

import "testing"

// Vector calculado de forma independiente con:
//
//	printf 'transportista011example23456789' | openssl dgst -sha256 \
//	  -hmac 's3cr3t-fake-client-secret' -binary | base64
func TestCalcularSecretHash(t *testing.T) {
	const esperado = "fzTogBKgpn/u+LVScA74lV73j4DkklS22hWPDj2R9iE="

	got := CalcularSecretHash("transportista01", "1example23456789", "s3cr3t-fake-client-secret")

	if got != esperado {
		t.Fatalf("CalcularSecretHash() = %q, esperado %q", got, esperado)
	}
}
