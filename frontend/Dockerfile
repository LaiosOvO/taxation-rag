FROM node:20-slim AS builder
WORKDIR /app

# 用淘宝镜像加速
COPY package.json package-lock.json* ./
RUN npm config set registry https://registry.npmmirror.com && \
    npm install --no-audit --no-fund --prefer-offline || npm install --no-audit --no-fund

COPY . .
# 相对路径 build
RUN BASE_PATH=./ npm run build

FROM nginx:alpine
COPY --from=builder /app/out /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
