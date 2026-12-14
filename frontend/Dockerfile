FROM node:24-alpine AS dependencies
WORKDIR /app
COPY package*.json ./
RUN npm ci

FROM node:24-alpine AS build
WORKDIR /app
COPY --from=dependencies /app/node_modules ./node_modules
COPY . .
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:24-alpine AS runtime
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
RUN addgroup --system --gid 1001 wolf && adduser --system --uid 1001 wolf
COPY --from=build --chown=wolf:wolf /app/.next/standalone ./
COPY --from=build --chown=wolf:wolf /app/.next/static ./.next/static
USER wolf
EXPOSE 3000
CMD ["node", "server.js"]
