"""SQLAlchemy models — 精简版：User / File / Chunk / ChatMessage."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey, Boolean, func
from sqlalchemy.orm import relationship
from pgvector.sqlalchemy import Vector

from app.database import Base


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    email = Column(String(128), unique=True, nullable=True)
    hashed_password = Column(String(255), nullable=False)
    is_superuser = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=func.now())


class File(Base):
    __tablename__ = "files"
    id = Column(Integer, primary_key=True, index=True)
    file_name = Column(String(255), nullable=False)
    object_name = Column(String(255), nullable=False)  # MinIO key
    file_size = Column(Integer)
    file_type = Column(String(32))
    owner_id = Column(Integer, ForeignKey("users.id"), index=True)
    is_public = Column(Boolean, default=False)
    content_text = Column(Text)  # markitdown 结果
    index_status = Column(String(16), default="pending")  # pending/indexing/completed/failed
    created_at = Column(DateTime, default=func.now())

    owner = relationship("User")
    chunks = relationship("Chunk", back_populates="file", cascade="all, delete-orphan")


class Chunk(Base):
    __tablename__ = "chunks"
    id = Column(Integer, primary_key=True, index=True)
    file_id = Column(Integer, ForeignKey("files.id", ondelete="CASCADE"), index=True)
    chunk_index = Column(Integer)
    text = Column(Text)
    embedding = Column(Vector(2048))  # GLM embedding-3 dim
    created_at = Column(DateTime, default=func.now())

    file = relationship("File", back_populates="chunks")


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    session_id = Column(String(64), index=True)
    rag_mode = Column(String(16))  # "traditional" / "hybrid" / "web"
    question = Column(Text)
    answer = Column(Text)
    sources = Column(Text)  # JSON array
    created_at = Column(DateTime, default=func.now())
