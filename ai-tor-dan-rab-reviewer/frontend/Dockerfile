# syntax=docker/dockerfile:1

# Landing page Jeli (/landing): proyek Vite terpisah dari SPA. Konteksnya masuk lewat additional_contexts
# (lihat docker-compose.yml) sebagai "landing-src". Hanya berkas yang dibutuhkan yang disalin.
FROM node:24-alpine AS landing-build
WORKDIR /landing
COPY --from=landing-src /package.json /package-lock.json ./
RUN npm ci --ignore-scripts
COPY --from=landing-src /index.html /vite.config.js ./
COPY --from=landing-src /src ./src
COPY --from=landing-src /public ./public
RUN npm run build

FROM node:24-alpine AS build

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .

# Empty = same-origin: browser calls /api/... on the nginx origin and
# nginx.conf proxies/translates them to the backend (see nginx.conf).
ARG VITE_API_BASE_URL=
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
RUN npm run build

FROM nginx:1.27-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
COPY --from=landing-build /landing/dist /usr/share/nginx/html/jeli
# Worker nginx membaca file sebagai user nginx; file dari public/ membawa mode sumbernya, dan di VPS
# (ACL folder tim: other::---) mode itu 660, sehingga favicon.png dijawab 403.
RUN chmod -R a+rX /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=10s --timeout=3s --retries=5 --start-period=5s \
  CMD wget -q -O /dev/null http://127.0.0.1/ || exit 1
