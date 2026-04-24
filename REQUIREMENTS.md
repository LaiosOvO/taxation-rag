# Taxation RAG — 需求文档

> 一个面向税务领域的轻量 RAG 系统，支持文件上传 + 多模式检索问答 + 联网搜索。

---

## 一、核心功能

### 1. 文件上传与文档解析
- **支持格式**：PDF / DOCX / XLSX / XLS / PPT / PPTX / MD / TXT / HTML
- **解析工具**：Markitdown 0.1.2（微软官方，Office 家族 + PDF 统一转 markdown）
- **存储**：MinIO 对象存储（原始文件 + markdown 文本分层存储）
- **索引**：解析完自动 embedding 入向量库

### 2. 多模式 RAG 问答
前端可切换 3 种模式：

| 模式 | 检索路径 | 适用场景 |
|---|---|---|
| **传统 RAG** | 向量召回 top-k → LLM | 简单问答、语义模糊检索 |
| **混合检索**（ES + Vector）| ES BM25 + 向量 rerank（参考 RAGFlow）| 精确税法法规查询、含专有名词 |
| **联网搜索增强** | Web Fetch → 实时网页 + 本地库 | 最新政策、时事解读 |

### 3. 联网搜索
- **实现参考**：opencode 的 `webfetch` tool + claude-engine 的 web_fetch
- **能力**：
  - 任意 URL → markdown 正文（去导航/广告/侧栏）
  - 检索引擎聚合（Google / Bing / DuckDuckGo 可选）
  - 结果与本地库一并进入 RAG context

### 4. LLM 调用
- **主模型**：GLM-5.1（智谱 Coding Plan 版，有无限 quota）
  - Base URL：`https://open.bigmodel.cn/api/coding/paas/v4`
  - Auth：Bearer Token（见 ops 配置，不入 git）
- **Embedding**：bge-m3 或智谱 embedding-3（根据吞吐选）
- **Reranker**：bge-reranker-v2-m3（混合检索必备）

---

## 二、非功能需求

- **私有化**：全部集群内部署，除联网搜索走代理外，无外部依赖
- **响应延迟**：问答首 token < 3s，完整答案 < 15s
- **吞吐**：同时 10 用户并发
- **运维**：一键 docker compose 启停，无状态后端（除 DB/MinIO/ES 持久化）

---

## 三、存储栈

| 组件 | 作用 | 版本 |
|---|---|---|
| **MinIO** | 对象存储（原始文件 + md 产物）| `minio:latest` |
| **PostgreSQL + pgvector** | 关系 + 向量索引（传统 RAG 路径）| `pgvector/pgvector:pg16` |
| **Milvus** | 向量库备选（大规模场景）| `milvusdb/milvus:v2.6.11` + etcd + minio |
| **Elasticsearch** | 全文索引（混合检索）| `elasticsearch:8.x` |
| **Redis** | Q&A 缓存 + 会话 | `redis:7-alpine` |

---

## 四、不要的模块（从 gsd-1 前端 copy 后删除）

保留：
- 登录/注册
- 文件管理（上传/删除/预览）
- AI 问答页（加模式切换 + 网搜开关）
- 系统设置（只保留 LLM 配置、代理配置）

删除：
- 订阅/内容采集
- 智能文档生成（doc-gen）
- 项目中心
- 工种/业务阶段管理
- 部门管理
- 数据权限管理（简化为公开 / 私有 二值）
- 角色/菜单管理（用硬编码 admin + user）
- 深度研究（deep_research）
- 模型训练
- 媒体处理

---

## 五、部署目标

- **生产服务器**：`115.190.19.198`（root / Laios1855! — 见 ops vault）
- **本地开发**：Vite dev server + backend docker compose
- **CI/CD**：gsd v2 CLI 自动推进（`gsd` 命令）

---

## 六、参考开源

| 项目 | 参考点 |
|---|---|
| [RAGFlow](https://github.com/infiniflow/ragflow) | 混合检索（ES + 向量 + rerank）架构 |
| [opencode](https://github.com/opencode) | webfetch tool 实现 |
| [claude-engine] | web_fetch tool 实现 |
| [Crawl4AI](https://github.com/unclecode/crawl4ai) | 网页解析 + stealth（可选） |
| [Markitdown](https://github.com/microsoft/markitdown) | 文档解析核心 |

---

## 七、目录结构

```
taxation-rag/
├── REQUIREMENTS.md          # 本文件
├── TECH-STACK.md            # 技术栈决策
├── docker-compose.yml       # 一键启动（minio+pg+es+redis）
├── backend/
│   ├── app/
│   │   ├── api/             # FastAPI endpoints
│   │   ├── core/
│   │   │   ├── markitdown_parser.py   # 文档解析
│   │   │   ├── webfetch.py            # 网络搜索（抄 opencode）
│   │   │   ├── rag_traditional.py     # 传统 RAG
│   │   │   ├── rag_hybrid.py          # 混合检索（ES + 向量）
│   │   │   └── llm.py                 # GLM 客户端
│   │   ├── models/          # SQLAlchemy
│   │   └── main.py
│   └── requirements.txt
└── frontend/                # 从 gsd-1/real-web copy，已精简
    ├── src/
    └── package.json
```
