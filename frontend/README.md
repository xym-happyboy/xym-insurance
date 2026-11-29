# frontend

React + Ant Design 保险商城和智能客服前端。

## 本地运行

```bash
npm install
npm run dev
```

访问 `http://localhost:5173`，Vite 会把 `/api` 代理到 `http://127.0.0.1:8001`。

## 构建

```bash
npm run build
```

产物在 `dist/`，可用仓库中的 `Dockerfile` 与 `nginx.conf` 部署（Nginx 会把 `/api` 反向代理到后端）。

## 后端地址配置

开发环境默认代理到 `http://127.0.0.1:8001`。如需覆盖，复制 `.env.example` 为 `.env.local` 后修改 `VITE_BACKEND_HOST` 和 `VITE_BACKEND_PORT`。

容器运行时通过 `BACKEND_HOST` 和 `BACKEND_PORT` 配置 Nginx 代理目标。
