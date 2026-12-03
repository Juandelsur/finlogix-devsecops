FROM nginxinc/nginx-unprivileged:1.30.6-alpine
# checkov:skip=CKV_DOCKER_3: la imagen base nginx-unprivileged ya crea y usa el usuario no root "nginx" (uid 101); no se declara USER propio porque no hay nada que cambiar.

# La imagen base trae módulos de nginx que no usamos (geoip, image-filter,
# njs, xslt) y fija nginx a una version exacta en /etc/apk/world. Quitamos
# los módulos y reinstalamos nginx sin version fija para tomar el parche de
# seguridad ya disponible en el repositorio de Alpine.
USER root
RUN apk update \
 && apk del nginx-module-geoip nginx-module-image-filter nginx-module-njs nginx-module-xslt \
 && apk add --no-cache --upgrade nginx \
 && apk upgrade --no-cache
USER nginx

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY public/ /usr/share/nginx/html/

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD wget -q -O /dev/null http://127.0.0.1:8080/ || exit 1
