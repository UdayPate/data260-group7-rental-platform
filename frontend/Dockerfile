# Frontend image: builds the React app, then serves it with nginx on port 80 (nginx.conf), which also
# passes /api/<service>/... on to each backend service. So the service URLs below are RELATIVE paths:
# the same build works at http://localhost and at a server's public IP, with no rebuild.
# docker-compose.yml builds it with VITE_USE_MOCKS=false: no mock data at all.
# (Mock mode with no URLs is `npm run dev`; see frontend/README.md.)

# ---- 1. build ----
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
ARG VITE_USE_MOCKS=false
ARG VITE_USER_API_BASE_URL=/api/user
ARG VITE_PROPERTY_API_BASE_URL=/api/property
ARG VITE_BOOKING_API_BASE_URL=/api/booking
ARG VITE_MESSAGING_API_BASE_URL=/api/messaging
ARG VITE_REVIEW_API_BASE_URL=/api/review
ARG VITE_AI_API_BASE_URL=/api/ai
ARG VITE_ANALYTICS_API_BASE_URL=/api/analytics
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
EXPOSE 80
