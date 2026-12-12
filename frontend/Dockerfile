FROM node:22-alpine AS builder
WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .
ARG INTERNAL_API_BASE_URL=http://backend:8000
ENV INTERNAL_API_BASE_URL=${INTERNAL_API_BASE_URL}
RUN npm run build

FROM node:22-alpine AS runner
WORKDIR /app
ENV NODE_ENV=production
ARG INTERNAL_API_BASE_URL=http://backend:8000
ENV INTERNAL_API_BASE_URL=${INTERNAL_API_BASE_URL}

COPY --from=builder /app/package.json ./package.json
COPY --from=builder /app/node_modules ./node_modules
COPY --from=builder /app/.next ./.next
COPY --from=builder /app/next.config.ts ./next.config.ts

EXPOSE 3000
CMD ["npm", "run", "start"]
