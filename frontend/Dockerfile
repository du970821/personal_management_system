FROM node:20-alpine AS build
ARG NPM_REGISTRY=
WORKDIR /app
COPY package.json package-lock.json ./
RUN if [ -n "$NPM_REGISTRY" ]; then npm config set registry "$NPM_REGISTRY"; fi && npm ci
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
RUN apk add --no-cache openssl curl \
    && rm -rf /usr/share/nginx/html/*
COPY --from=build /app/dist /usr/share/nginx/html
COPY nginx/nginx.conf /etc/nginx/nginx.conf
COPY nginx/entrypoint.sh /usr/local/bin/pms-nginx-entrypoint.sh
RUN chmod 755 /usr/local/bin/pms-nginx-entrypoint.sh \
    && mkdir -p /etc/nginx/certs /tmp/nginx \
    && chown -R nginx:nginx /etc/nginx/certs /tmp/nginx /var/log/nginx
USER nginx
EXPOSE 8443
ENTRYPOINT ["/usr/local/bin/pms-nginx-entrypoint.sh"]
