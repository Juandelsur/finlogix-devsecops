package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/aws/aws-sdk-go-v2/aws"
	awsconfig "github.com/aws/aws-sdk-go-v2/config"
	"github.com/aws/aws-sdk-go-v2/service/cognitoidentityprovider"

	"github.com/MicahParks/keyfunc/v3"

	"github.com/Juandelsur/finlogix-devsecops/backend/internal/auth"
	"github.com/Juandelsur/finlogix-devsecops/backend/internal/config"
	"github.com/Juandelsur/finlogix-devsecops/backend/internal/healthcheck"
	"github.com/Juandelsur/finlogix-devsecops/backend/internal/httpapi"
	"github.com/Juandelsur/finlogix-devsecops/backend/internal/liquidaciones"
)

func main() {
	modoHealthcheck := flag.Bool("healthcheck", false, "consulta /health del propio proceso y termina con 0 o 1")
	flag.Parse()

	if *modoHealthcheck {
		os.Exit(ejecutarHealthcheck())
	}

	logger := slog.New(slog.NewJSONHandler(os.Stdout, nil))
	// Reemplazamos el logger por defecto para que las librerías que usan
	// slog.Default() (hoy keyfunc/jwkset al refrescar el JWKS) emitan JSON
	// a stdout en lugar del texto que trae log/slog por defecto a stderr.
	slog.SetDefault(logger)

	cfg, err := config.Load()
	if err != nil {
		logger.Error("configuracion invalida", "error", err.Error())
		os.Exit(1)
	}

	api, err := construirAPI(cfg, logger)
	if err != nil {
		logger.Error("no fue posible inicializar la API", "error", err.Error())
		os.Exit(1)
	}

	servidor := api.NewServidor(":" + cfg.Port)

	go func() {
		logger.Info("servidor escuchando", "addr", servidor.Addr)
		if err := servidor.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			logger.Error("error del servidor", "error", err.Error())
			os.Exit(1)
		}
	}()

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()
	<-ctx.Done()

	logger.Info("apagando servidor")
	shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	if err := servidor.Shutdown(shutdownCtx); err != nil {
		logger.Error("error al apagar el servidor", "error", err.Error())
		os.Exit(1)
	}
}

// ejecutarHealthcheck es el modo invocado por el HEALTHCHECK del contenedor:
// no depende de Cognito ni del resto de la configuracion, solo del puerto en
// que escucha este mismo proceso.
func ejecutarHealthcheck() int {
	port := os.Getenv("PORT")
	if port == "" {
		port = "8080"
	}

	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()

	url := fmt.Sprintf("http://127.0.0.1:%s/health", port)
	if err := healthcheck.Verificar(ctx, http.DefaultClient, url); err != nil {
		fmt.Fprintln(os.Stderr, "healthcheck fallido:", err)
		return 1
	}
	return 0
}

func construirAPI(cfg config.Config, logger *slog.Logger) (*httpapi.API, error) {
	ctx := context.Background()

	// InitiateAuth/RespondToAuthChallenge no evaluan politicas IAM; evitamos
	// depender de la cadena de credenciales de AWS.
	awsCfg, err := awsconfig.LoadDefaultConfig(ctx,
		awsconfig.WithRegion(cfg.AWSRegion),
		awsconfig.WithCredentialsProvider(aws.AnonymousCredentials{}),
	)
	if err != nil {
		return nil, fmt.Errorf("cargar configuracion de aws: %w", err)
	}

	cognitoClient := cognitoidentityprovider.NewFromConfig(awsCfg)

	issuer := fmt.Sprintf("https://cognito-idp.%s.amazonaws.com/%s", cfg.AWSRegion, cfg.CognitoUserPoolID)
	jwksURL := issuer + "/.well-known/jwks.json"

	kf, err := keyfunc.NewDefaultCtx(ctx, []string{jwksURL})
	if err != nil {
		return nil, fmt.Errorf("inicializar jwks: %w", err)
	}

	return &httpapi.API{
		Autenticador: &auth.CognitoAutenticador{
			Client:       cognitoClient,
			ClientID:     cfg.CognitoClientID,
			ClientSecret: cfg.CognitoClientSecret,
		},
		Verificador: &auth.JWTVerificador{
			Keyfunc:  kf.Keyfunc,
			Issuer:   issuer,
			ClientID: cfg.CognitoClientID,
		},
		Revocador: &auth.CognitoRevocador{
			Client: cognitoClient,
		},
		Repositorio: liquidaciones.EnMemoria{},
		Logger:      logger,
	}, nil
}
