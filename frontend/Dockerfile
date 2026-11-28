FROM node:22-alpine
WORKDIR /app
ARG VITE_API_URL=/api
ENV VITE_API_URL=${VITE_API_URL}
COPY package*.json ./
RUN npm install --no-audit --no-fund
COPY . .
RUN npm run build
EXPOSE 5173
CMD ["npm","run","preview","--","--host","0.0.0.0","--port","5173","--strictPort"]

