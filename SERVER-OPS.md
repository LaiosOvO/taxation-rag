# 生产服务器 Ops 笔记

> 仅供内部参考，**不要提交到公开仓库**。

## 服务器

- **IP**: `115.190.19.198`
- **账号**: `root` / `Laios1855!`
- **部署目录**: `/opt/taxation-rag`

## 现有容器（保留）

```
minio/minio:latest           # 保留（对象存储）
pgvector/pgvector:pg16       # 保留（PG + 向量）
milvusdb/milvus:v2.6.11      # 保留（向量库备选）
redis:7.2-alpine             # 保留
zilliz/attu:latest           # Milvus 管理 UI（保留）
quay.io/coreos/etcd:v3.5.25  # Milvus 依赖（保留）
```

## 待清理（wiki 相关）

```
wiki_nginx_1                 # 删
wiki_backend_1               # 删
wiki_db_1 (pgvector 实例)    # 删（用新 pgvector:pg16）
backend-backend-1            # 删（旧的 wiki backend）
backend-postgres-1           # 删（wiki 的 PG）
backend-minio-1              # 保留/迁移
backend-redis-1              # 删（合并到 redis-server）
```

## 清理命令

```bash
ssh root@115.190.19.198
docker ps --filter "name=wiki_" --format "{{.ID}}" | xargs -r docker rm -f
docker ps --filter "name=backend-" --format "{{.ID}}" | xargs -r docker rm -f
# 清理 dangling 卷
docker volume prune -f
```

## 部署

```bash
cd /opt/taxation-rag
git pull  # 或 rsync 本地代码过来
docker compose up -d --build
```

## LLM 配额来源

从 `~/.config/opencode/opencode.json` 的 `zhipuai-coding-plan` provider 读取，**仅本地使用**。生产环境通过 env `GLM_API_KEY` 注入。
