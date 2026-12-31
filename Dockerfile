FROM python:3.12-alpine
# ffmpeg (+ffprobe): snapshots, live view (HLS), later recording. tzdata for local time. OpenSSL verifies OIDC signatures. Python uses only the standard library.
RUN apk add --no-cache ffmpeg tzdata openssl ca-certificates
WORKDIR /app
COPY rackrec ./rackrec
COPY tools ./tools
COPY web/index.html web/styles.css web/app.js web/manifest.json web/icon.svg web/icon-192.png web/icon-512.png web/apple-touch-icon.png web/sw.js web/demo-sites.webp ./web/
COPY web/vendor ./web/vendor
ENV RR_DATA=/data RR_REC=/recordings RR_WEB=/app/web RR_PORT=9996 PYTHONUNBUFFERED=1
VOLUME ["/data", "/recordings"]
EXPOSE 9996
HEALTHCHECK --interval=60s --timeout=5s CMD wget -qO- http://127.0.0.1:${RR_PORT}/api/state >/dev/null || exit 1
CMD ["python", "-m", "rackrec"]
