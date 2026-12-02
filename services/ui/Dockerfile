# M1 Web UI: built once, served by an unprivileged nginx. The API address is
# written into /config.js when the container starts (API_BASE), never baked in.
#   docker build -t ui:<commit-sha> services/ui
FROM node:22.12.0-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27.3-alpine
# Patch OS packages (Trivy gate), then drop back to the unprivileged nginx user.
USER root
RUN apk upgrade --no-cache
USER 101
COPY --from=build --chown=101:101 /app/dist /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --chmod=0755 docker-entrypoint.sh /docker-entrypoint.d/40-config.sh
ENV API_BASE=/api/v1
EXPOSE 8080
