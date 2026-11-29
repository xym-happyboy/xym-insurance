# 安心保 · 智能保险商城

一个「保险商城 + AI 保险顾问」的演示项目：前台可以浏览保险产品、进入智能顾问对话、确认并保存推荐方案、走投保流程；后端是基于 LangGraph 的多工作流 Agent，带 RAG 条款检索与人工确认中断。

## 目录结构

```
xym-insurance/
├── agent-service/                 # Python 后端（FastAPI + LangGraph）
│   ├── app/
│   │   ├── agents/                # 意图路由、保险顾问、闲聊、工具
│   │   ├── modules/               # 产品、会话、对话、保险方案
│   │   ├── rag/                   # 条款解析、切片、Milvus 检索
│   │   ├── infra/                 # 数据库、LangGraph Checkpointer
│   │   └── main.py                # 应用入口
│   ├── data/raw/                  # 条款 PDF、费率原始文件
│   ├── scripts/ingest_rag.py      # 条款入库脚本
│   └── .env.example
├── frontend/                      # React + Vite + Ant Design
│   └── src/
└── deploy/                        # PostgreSQL / Milvus / MinIO / Attu
```

## 运行环境

| 组件      | 版本要求                                             |
| ------- | ------------------------------------------------ |
| Python  | 3.14（由 `uv` 管理，见 `agent-service/pyproject.toml`） |
| Node.js | 20+（当前使用 22）                                     |
| Docker  | 用于启动 PostgreSQL / Milvus / MinIO / Attu          |
| Ollama  | 需拉取 `qwen3-embedding:0.6b`，供 RAG 向量化使用           |

## 启动步骤

### 1. 启动基础设施

```bash
cd deploy
docker compose up -d
```

启动后：

- PostgreSQL：`localhost:5432`（库/用户/密码默认 `insurance` / `insurance` / `insurance123`）
- Milvus：`localhost:19530`
- MinIO：`localhost:9000`（控制台 `9001`）
- Attu：`http://localhost:3000`

首次启动会自动执行 `deploy/postgres/init/*.sql`，建表并写入演示数据。

### 2. 配置后端环境变量

```bash
cd agent-service
cp .env.example .env
```

至少需要填写 `DEEPSEEK_API_KEY`、`MINERU_TOKEN`；本地开发时把 `DB_HOST`、`MILVUS_HOST` 改成 `127.0.0.1`。

### 3. 安装依赖并启动后端

```bash
cd agent-service
uv sync
uv run python -m app.main
```

- 服务地址：`http://127.0.0.1:8001`
- 健康检查：`GET /health`
- API 文档：`http://127.0.0.1:8001/docs`

> Windows 下 psycopg 的异步连接池必须使用 SelectorEventLoop。`python -m app.main` 已自动处理；若直接用 `uvicorn app.main:app` 启动，`app.main` 导入时也会切换事件循环策略。

### 4. 构建条款知识库（可选）

```bash
cd agent-service
uv run python scripts/ingest_rag.py
```

脚本会遍历 `products` 表中的在售产品，按 `clause_name` 从 `data/raw/kb/` 读取条款 PDF，经 MinerU 解析、大模型整理后切片：子块写入 Milvus，父块写入 PostgreSQL 的 `parent_chunks`。

### 5. 启动前端

```bash
cd frontend
npm install
npm run dev
```

访问 `http://localhost:5173`，Vite 会把 `/api` 代理到 `127.0.0.1:8001`。

## 接口一览

| 方法           | 路径                                                     | 说明                                                   |
| ------------ | ------------------------------------------------------ | ---------------------------------------------------- |
| GET          | `/api/v1/products`                                     | 产品列表，可选 `category`                                   |
| GET          | `/api/v1/products/candidates`                          | 候选产品，`categories`、`premium_max`、`limit_per_category` |
| POST/GET     | `/api/v1/chat-threads`                                 | 创建 / 查询会话                                            |
| PATCH/DELETE | `/api/v1/chat-threads/{id}`                            | 重命名 / 删除会话                                           |
| GET          | `/api/v1/chat-threads/{id}/messages`                   | 历史消息，附当前待确认中断                                        |
| POST         | `/api/v1/chat`                                         | SSE 对话接口                                             |
| GET          | `/api/v1/insurance-plans/{id}`                         | 方案详情（含方案项与产品）                                        |
| PATCH        | `/api/v1/insurance-plans/{id}/items/{item_id}/insured` | 投保后置方案项为已投保                                          |

业务接口通过 `x-user-id` 请求头识别用户（当前前端使用演示账号 `id=1`）。

### 对话 SSE 事件

| event             | 数据                                                           | 说明         |
| ----------------- | ------------------------------------------------------------ | ---------- |
| `message`         | 文本增量                                                         | 模型流式输出     |
| `interrupt`       | `{plan, confirm_info, action}`                               | 方案保存前的人工确认 |
| `additional_info` | `{candidate_products}` / `{clause_sources}` / `{plan_items}` | 前端卡片数据     |
| `done`            | `[DONE]`                                                     | 本轮结束       |

请求体二选一：

```json
{ "thread_id": "...", "message": "我想给 30 岁的人买重疾险" }
```

```json
{ "thread_id": "...", "decision": { "action": "approve" } }
```

# 

## 已知限制

1. 登录是前端演示态，后端没有账号体系；接入真实鉴权时需要替换 `AuthModal` 与 `x-user-id` 来源。
2. 理赔工作流、转人工工作流目前只有占位回复，未接入业务系统。
3. 保单卡片（`policies`）前端已支持渲染，但后端暂未提供保单查询工具与接口。
4. 条款入库依赖 MinerU 与 Ollama，首次构建耗时较长。
5. `.env` 中曾提交真实 API Key，建议在密钥平台轮换后重新填写；仓库中请只保留 `.env.example`。
