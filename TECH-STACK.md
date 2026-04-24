# Taxation RAG — 技术栈

---

## 一、整体架构

```
┌──────────────────────────────────────────────────────┐
│                   前端 (Vite + React)                 │
│  - 登录 / 文件管理 / AI 问答（含 RAG 模式切换+网搜）    │
└───────────────────────┬──────────────────────────────┘
                        │ HTTP JSON / SSE 流
┌───────────────────────▼──────────────────────────────┐
│               后端 (FastAPI + Py 3.11)               │
│  ┌─────────────────────────────────────────────────┐ │
│  │  API Layer (auth / files / chat / settings)     │ │
│  └──────────┬──────────────────────────────────────┘ │
│             │                                         │
│  ┌──────────▼──────────┐  ┌──────────────────────┐  │
│  │  文档解析             │  │  RAG 检索            │  │
│  │  Markitdown          │  │  ┌─────────────┐     │  │
│  └──────────┬──────────┘  │  │ 传统：向量  │     │  │
│             │              │  │ pgvector    │     │  │
│             │              │  └─────────────┘     │  │
│             │              │  ┌─────────────┐     │  │
│             │              │  │ 混合：ES+向 │     │  │
│             │              │  │ BM25+rerank │     │  │
│             │              │  └─────────────┘     │  │
│             │              │  ┌─────────────┐     │  │
│             │              │  │ 网搜：实时  │     │  │
│             │              │  │ webfetch    │     │  │
│             │              │  └─────────────┘     │  │
│             │              └──────────┬───────────┘  │
│             │                         │              │
│  ┌──────────▼─────────────────────────▼──────────┐   │
│  │  LLM (GLM-5.1 Coding Plan)                     │   │
│  └────────────────────────────────────────────────┘   │
└───────────────────────┬──────────────────────────────┘
                        │
┌───────────────────────▼──────────────────────────────┐
│                   数据层                              │
│  MinIO (对象存储) | pgvector (关系+向量)             │
│  Elasticsearch   | Redis (缓存)                      │
└──────────────────────────────────────────────────────┘
```

---

## 二、核心组件

### 2.1 前端

| 项 | 版本/版本范围 | 用途 |
|---|---|---|
| React | 18.x | UI |
| Vite | 7.x | 构建 |
| TypeScript | 5.x | 类型 |
| Tailwind CSS | 3.x | 样式 |
| React Router | 6.x | 路由 |
| React Markdown | latest | Markdown 渲染（问答结果） |

**源**：从 `medical-rag/real-web` copy，删除订阅/项目/文档生成等模块，加 RAG 模式切换器。

### 2.2 后端

| 项 | 版本 | 用途 |
|---|---|---|
| Python | 3.11 | 运行时（browser-use 要求 ≥3.11）|
| FastAPI | latest | HTTP 框架 |
| SQLAlchemy | 2.x | ORM |
| psycopg2-binary | 2.9+ | PG 驱动 |
| **Markitdown** | 0.1.2 | 文档解析核心 |
| openai / litellm | latest | LLM SDK（兼容 GLM）|
| pgvector | 0.2.x | PG 向量插件 |
| elasticsearch-py | 8.x | ES 客户端 |
| redis-py | 5.x | Redis 客户端 |
| httpx | 0.27.2 | HTTP 客户端（pin 避免 openai 不兼容）|
| BeautifulSoup4 | 4.x | HTML 解析（webfetch 需要）|
| **Crawl4AI**（可选） | 0.6.x | 高级网页解析 |

### 2.3 LLM 配置

```python
# backend/app/core/llm.py
GLM_BASE_URL = "https://open.bigmodel.cn/api/coding/paas/v4"
GLM_API_KEY = os.environ["GLM_API_KEY"]  # 从 env 读，不 hardcode
CHAT_MODEL = "glm-5.1"  # 主答案
EMBEDDING_MODEL = "embedding-3"  # 智谱 embedding
```

Bearer 鉴权，OpenAI 兼容。

### 2.4 存储

| 服务 | 端口 | 容器镜像 | 数据卷 |
|---|---|---|---|
| MinIO | 9000 / 9001 | `minio/minio:latest` | `/data` |
| PostgreSQL + pgvector | 5432 | `pgvector/pgvector:pg16` | `/var/lib/postgresql/data` |
| Elasticsearch | 9200 | `docker.elastic.co/elasticsearch/elasticsearch:8.15.0` | `/usr/share/elasticsearch/data` |
| Redis | 6379 | `redis:7-alpine` | `/data` |
| **Milvus**（可选）| 19530 | `milvusdb/milvus:v2.6.11` | `/var/lib/milvus` |

---

## 三、关键模块实现思路

### 3.1 传统 RAG（`rag_traditional.py`）

```python
# 上传 → Markitdown 转 md → 分块 → GLM embedding-3 → pgvector
# 查询 → question embedding → pgvector 相似度 top-k → LLM 生成
```

- 分块：`MAX_CHUNK_CHARS=2000`, `OVERLAP=200`
- 相似度：cosine, HNSW 索引
- 召回数：top-20 → 截断到 8000 字符 prompt 上限

### 3.2 混合检索（`rag_hybrid.py`，参考 RAGFlow）

```python
# 入库：
#   - pgvector embedding（与传统路径共用）
#   - ES index (mapping: content, keywords.analyzer=ik_smart)
#
# 查询：
#   - ES BM25 top-50 + pgvector top-50 → 合并去重
#   - bge-reranker-v2-m3 rerank → top-10
#   - LLM 生成答案
```

- ES mapping：`ik_smart` 分词，keyword + text 双字段
- 向量权重 0.6，BM25 权重 0.4（可调）
- Reranker 可选（关闭则用 RRF fusion）

### 3.3 Web Fetch（`webfetch.py`，参考 opencode / claude-engine）

```python
async def web_fetch(url: str, prompt: str | None = None) -> dict:
    """URL → HTML → Markdown → 可选：LLM 摘要/问答"""
    # 1. httpx 请求（带代理、UA、重定向）
    # 2. BeautifulSoup + readability 提取正文
    # 3. markdownify 转 markdown
    # 4. prompt 提供时，用 LLM 对 md 做 prompt 问答（fit 模式）
    # 5. 失败回退 Crawl4AI /md endpoint
    return {"url": final_url, "markdown": md, "title": title}
```

**特性**：
- 15 min 缓存（相同 URL+prompt 短路复用）
- 1MB 内容上限（避免超长页面爆 context）
- 自动重定向跟随
- 默认走代理（国外站点）

### 3.4 LLM 调用

```python
# backend/app/core/llm.py
import openai
client = openai.OpenAI(
    base_url=GLM_BASE_URL,
    api_key=GLM_API_KEY,
)

def completion(prompt: str, model: str = "glm-5.1") -> str:
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=4096,
    )
    return resp.choices[0].message.content
```

---

## 四、开发工作流

1. **本地开发**
   ```bash
   cd /Users/admin/ai/resume/taxation-rag
   docker compose up -d minio postgres elasticsearch redis
   cd backend && uvicorn app.main:app --reload
   cd frontend && npm run dev
   ```

2. **生产部署**（`115.190.19.198`）
   ```bash
   # ssh root@115.190.19.198
   cd /opt/taxation-rag
   docker compose up -d --build
   ```

3. **GSD v2 推进**
   ```bash
   gsd init taxation-rag   # 初始化项目
   gsd milestone "传统 RAG MVP"
   gsd dispatch            # 自动推进下一个 slice
   ```

---

## 五、环境变量（.env.example）

```ini
# LLM
GLM_API_KEY=334050386f01c513d4ca7194584d824b.b39mVQMTFEq0ZQRs
GLM_BASE_URL=https://open.bigmodel.cn/api/coding/paas/v4
CHAT_MODEL=glm-5.1
EMBEDDING_MODEL=embedding-3

# 代理（联网搜索走 82）
HTTP_PROXY=http://192.168.3.82:7890
HTTPS_PROXY=http://192.168.3.82:7890
NO_PROXY=localhost,.cn,.internal

# 存储
MINIO_ENDPOINT=minio:9000
MINIO_ACCESS_KEY=minioadmin
MINIO_SECRET_KEY=minioadmin123
MINIO_BUCKET=taxation-rag

DATABASE_URL=postgresql://rag:ragpwd@postgres:5432/taxation_rag
ES_URL=http://elasticsearch:9200
REDIS_URL=redis://redis:6379/0
```

---

## 六、与 gsd-1 (medical-rag) 的对比

| 维度 | gsd-1 (medical-rag) | taxation-rag |
|---|---|---|
| 领域 | 医疗器械法规问答 | 税务法规问答 |
| 文档解析 | MinerU + VLM + PageIndex | Markitdown（统一，简化）|
| 向量 | pgvector + BGE-M3 | pgvector + GLM embedding-3 |
| 全文 | 无 | Elasticsearch（新加）|
| LLM | Gemma-4-26B（自托管）| GLM-5.1（智谱 Coding Plan）|
| 网搜 | Firecrawl + Crawl4AI + FlareSolverr 链 | webfetch 单层（抄 opencode）|
| 订阅 | 完整订阅系统 | 无 |
| 权限 | 复杂数据权限规则 | 简化为公开/私有 |
| 代码规模 | ~15k Py + 前端 30 页 | 目标 ~3k Py + 前端 5 页 |
