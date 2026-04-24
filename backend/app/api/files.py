"""文件管理 API：上传 / 列表 / 删除。上传后自动解析 + 索引。"""
from __future__ import annotations

import logging
import threading
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File as UFile
from sqlalchemy.orm import Session

from app.database import get_db, settings
from app.models import File, Chunk
from app.api.auth import get_current_user
from app.core import markitdown_parser, rag_traditional, rag_hybrid
from minio import Minio
from io import BytesIO

logger = logging.getLogger(__name__)
router = APIRouter()

_minio: Minio | None = None


def minio_client() -> Minio:
    global _minio
    if _minio is None:
        _minio = Minio(
            settings.minio_endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key,
            secure=settings.minio_secure,
        )
        if not _minio.bucket_exists(settings.minio_bucket):
            _minio.make_bucket(settings.minio_bucket)
    return _minio


def _index_background(file_id: int) -> None:
    """解析 + 双路索引（pgvector + ES）。"""
    from app.database import SessionLocal
    db = SessionLocal()
    try:
        f = db.query(File).filter_by(id=file_id).first()
        if not f or not f.content_text:
            return
        f.index_status = "indexing"
        db.commit()
        # pgvector
        n = rag_traditional.index_file(db, f, f.content_text)
        # ES 同步
        for c in db.query(Chunk).filter_by(file_id=f.id).all():
            try:
                rag_hybrid.index_chunk(c.id, f.id, c.text)
            except Exception as exc:
                logger.warning("[files] ES index 失败 chunk=%s: %s", c.id, exc)
        f.index_status = "completed"
        db.commit()
        logger.info("[files] file %s indexed: %d chunks", f.file_name, n)
    except Exception as exc:
        logger.exception("[files] index 失败 file_id=%s: %s", file_id, exc)
        if f:
            f.index_status = "failed"
            db.commit()
    finally:
        db.close()


@router.post("/upload")
async def upload(f: UploadFile = UFile(...), is_public: bool = False, db: Session = Depends(get_db), user=Depends(get_current_user)):
    data = await f.read()
    import uuid
    ext = (f.filename or "file").rsplit(".", 1)[-1].lower() if "." in (f.filename or "") else ""
    object_name = f"{uuid.uuid4()}.{ext}" if ext else str(uuid.uuid4())
    minio_client().put_object(
        settings.minio_bucket,
        object_name,
        BytesIO(data),
        length=len(data),
        content_type=f.content_type or "application/octet-stream",
    )
    # 同步解析（快）
    content = markitdown_parser.parse_bytes(data, f.filename or "file") or ""
    file_row = File(
        file_name=f.filename or object_name,
        object_name=object_name,
        file_size=len(data),
        file_type=ext,
        owner_id=user.id,
        is_public=is_public,
        content_text=content,
        index_status="pending" if content else "failed",
    )
    db.add(file_row)
    db.commit()
    db.refresh(file_row)
    # 后台索引
    if content:
        threading.Thread(target=_index_background, args=(file_row.id,), daemon=True).start()
    return {
        "id": file_row.id,
        "file_name": file_row.file_name,
        "file_size": file_row.file_size,
        "index_status": file_row.index_status,
        "content_length": len(content),
    }


@router.get("")
def list_files(db: Session = Depends(get_db), user=Depends(get_current_user)):
    q = db.query(File)
    if not user.is_superuser:
        q = q.filter((File.owner_id == user.id) | (File.is_public == True))  # noqa: E712
    files = q.order_by(File.created_at.desc()).all()
    return [
        {
            "id": x.id,
            "file_name": x.file_name,
            "file_size": x.file_size,
            "file_type": x.file_type,
            "is_public": x.is_public,
            "index_status": x.index_status,
            "created_at": x.created_at.isoformat() if x.created_at else None,
        }
        for x in files
    ]


@router.delete("/{file_id}")
def delete(file_id: int, db: Session = Depends(get_db), user=Depends(get_current_user)):
    f = db.query(File).filter_by(id=file_id).first()
    if not f:
        raise HTTPException(404, "not found")
    if not user.is_superuser and f.owner_id != user.id:
        raise HTTPException(403, "only owner can delete")
    try:
        minio_client().remove_object(settings.minio_bucket, f.object_name)
    except Exception:
        pass
    db.delete(f)
    db.commit()
    return {"deleted": file_id}
