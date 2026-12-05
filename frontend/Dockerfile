# syntax=docker/dockerfile:1.7
# AgentForge UI: static build served by unprivileged nginx, which also proxies
# /api and /health to the backend. Build context: frontend/.
#
# Targets: `runtime` (default) and `dev` (Vite dev server with hot reload).

ARG NODE_IMAGE=node:22-bookworm-slim
ARG NGINX_IMAGE=nginxinc/nginx-unprivileged:1.29-alpine

FROM ${NODE_IMAGE} AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci

FROM deps AS dev
COPY . .
ENV VITE_DEV_HOST=0.0.0.0
EXPOSE 5173
CMD ["npm", "run", "dev"]

FROM deps AS build
COPY . .
RUN npm run build

FROM ${NGINX_IMAGE} AS runtime
# Apply Alpine security updates at build time (the base image can lag behind).
USER root
RUN apk upgrade --no-cache
USER 101
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=3s --start-period=5s --retries=3 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/healthz"]
