# Next.js в режиме output: "standalone" — в образ попадают только нужные для запуска файлы
FROM node:24-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci

FROM node:24-alpine AS build
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .
# next.config (в том числе прокси /api/* → BACKEND_URL) вшивается в сборку,
# поэтому адрес API нужен уже на этапе build
ARG BACKEND_URL=http://api:8000
# публичный адрес сайта — для абсолютных ссылок в метаданных (Open Graph), robots и sitemap
ARG SITE_URL=http://localhost:3000
ENV BACKEND_URL=$BACKEND_URL \
    SITE_URL=$SITE_URL \
    NEXT_TELEMETRY_DISABLED=1 \
    NEXT_OUTPUT=standalone
RUN npm run build

FROM node:24-alpine AS run
WORKDIR /app
ENV NODE_ENV=production \
    PORT=3000 \
    HOSTNAME=0.0.0.0 \
    NEXT_TELEMETRY_DISABLED=1
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
COPY --from=build --chown=node:node /app/public ./public
USER node
EXPOSE 3000
CMD ["node", "server.js"]
