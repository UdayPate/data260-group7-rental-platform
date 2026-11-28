# Frontend image: builds the React app, then serves it with nginx on port 5173.
# Built by the root docker-compose.yml, which passes the real service URLs below.
# docker-compose.yml passes the real service URLs and VITE_USE_MOCKS=false: no mock data at all.
# (Mock mode with no URLs is `npm run dev`; see frontend/README.md.)

# ---- 1. build ----
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG VITE_USE_MOCKS=false
ARG VITE_USER_API_BASE_URL=http://localhost:8001
ARG VITE_PROPERTY_API_BASE_URL=http://localhost:8002
ARG VITE_BOOKING_API_BASE_URL=http://localhost:8003
ARG VITE_MESSAGING_API_BASE_URL=http://localhost:8004
ARG VITE_REVIEW_API_BASE_URL=http://localhost:8005
ARG VITE_AI_API_BASE_URL=http://localhost:8007
ARG VITE_ANALYTICS_API_BASE_URL=http://localhost:8006
ARG VITE_SHOW_DEMO_ACCOUNTS=false
ENV VITE_USE_MOCKS=$VITE_USE_MOCKS \
    VITE_USER_API_BASE_URL=$VITE_USER_API_BASE_URL \
    VITE_PROPERTY_API_BASE_URL=$VITE_PROPERTY_API_BASE_URL \
    VITE_BOOKING_API_BASE_URL=$VITE_BOOKING_API_BASE_URL \
    VITE_MESSAGING_API_BASE_URL=$VITE_MESSAGING_API_BASE_URL \
    VITE_REVIEW_API_BASE_URL=$VITE_REVIEW_API_BASE_URL \
    VITE_AI_API_BASE_URL=$VITE_AI_API_BASE_URL \
    VITE_ANALYTICS_API_BASE_URL=$VITE_ANALYTICS_API_BASE_URL \
    VITE_SHOW_DEMO_ACCOUNTS=$VITE_SHOW_DEMO_ACCOUNTS
RUN npm run build

# ---- 2. serve ----
FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 5173
