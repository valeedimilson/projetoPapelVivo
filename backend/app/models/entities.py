from __future__ import annotations

import enum
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class JobState(str, enum.Enum):
    UPLOADED = "UPLOADED"
    PROCESSING_IMAGE = "PROCESSING_IMAGE"
    SEGMENTING = "SEGMENTING"
    WAITING_FOR_MODEL = "WAITING_FOR_MODEL"
    VALIDATING_MODEL = "VALIDATING_MODEL"
    OPTIMIZING = "OPTIMIZING"
    GENERATING_TARGET = "GENERATING_TARGET"
    READY = "READY"
    FAILED = "FAILED"


class MorphologyProfile(str, enum.Enum):
    HUMANOID = "humanoid"
    QUADRUPED = "quadruped"
    WINGED = "winged"
    TENTACLE = "tentacle"
    FLOATING = "floating"
    PUPPET_2_5D = "2.5d_puppet"


class RenderMode(str, enum.Enum):
    GLB_3D = "3d_glb"
    FALLBACK_2_5D = "2.5d_fallback"


class AnimationCode(str, enum.Enum):
    IDLE = "idle"
    JUMP_OUT = "jump_out"
    JUMP_BACK = "jump_back"
    WALK = "walk"
    DANCE = "dance"
    SPIN = "spin"
    WAVE = "wave"


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="admin", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    projects: Mapped[List["Project"]] = relationship("Project", back_populates="owner")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    school_class: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    access_code: Mapped[Optional[str]] = mapped_column(String(32), index=True, nullable=True)
    owner_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    retention_days: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    external_ai_allowed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    allowed_providers: Mapped[List[str]] = mapped_column(JSON, default=lambda: ["manual_glb"], nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    owner: Mapped[Optional["User"]] = relationship("User", back_populates="projects")
    drawings: Mapped[List["Drawing"]] = relationship("Drawing", back_populates="project", cascade="all, delete-orphan")
    characters: Mapped[List["Character"]] = relationship("Character", back_populates="project")


class Drawing(Base):
    __tablename__ = "drawings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    project_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    # Minimização de dados pessoais: apenas apelido opcional da criança/aluno, sem CPF/nome completo/e-mail
    author_nickname: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(64), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    quality_score: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)

    # Caminhos separados no storage S3/R2 ou local
    original_storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    corrected_storage_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    segmented_storage_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    mask_storage_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    preview_storage_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    # Estrutura preparada para partes do personagem (cabeça, corpo, asas, tentáculos, etc.)
    segmentation_metadata: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(40), default=JobState.UPLOADED.value, nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    project: Mapped[Optional["Project"]] = relationship("Project", back_populates="drawings")
    characters: Mapped[List["Character"]] = relationship("Character", back_populates="drawing", cascade="all, delete-orphan")
    jobs: Mapped[List["ProcessingJob"]] = relationship("ProcessingJob", back_populates="drawing", cascade="all, delete-orphan")


class Character(Base):
    __tablename__ = "characters"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    drawing_id: Mapped[str] = mapped_column(String(36), ForeignKey("drawings.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    morphology_profile: Mapped[str] = mapped_column(String(40), default=MorphologyProfile.HUMANOID.value, nullable=False)
    render_mode: Mapped[str] = mapped_column(String(32), default=RenderMode.GLB_3D.value, nullable=False)
    active_model_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("models.id", ondelete="SET NULL", use_alter=True, name="fk_character_active_model"),
        nullable=True,
    )
    mindar_target_storage_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    mindar_target_generated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    visual_preservation_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    is_public_showcase: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(40), default=JobState.WAITING_FOR_MODEL.value, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    drawing: Mapped["Drawing"] = relationship("Drawing", back_populates="characters")
    project: Mapped[Optional["Project"]] = relationship("Project", back_populates="characters")
    models: Mapped[List["CharacterModel3D"]] = relationship(
        "CharacterModel3D",
        back_populates="character",
        foreign_keys="CharacterModel3D.character_id",
        cascade="all, delete-orphan",
    )
    active_model: Mapped[Optional["CharacterModel3D"]] = relationship(
        "CharacterModel3D",
        foreign_keys=[active_model_id],
        post_update=True,
    )
    animations: Mapped[List["CharacterAnimation"]] = relationship(
        "CharacterAnimation",
        back_populates="character",
        cascade="all, delete-orphan",
    )
    jobs: Mapped[List["ProcessingJob"]] = relationship("ProcessingJob", back_populates="character")


class CharacterModel3D(Base):
    __tablename__ = "models"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    character_id: Mapped[str] = mapped_column(String(36), ForeignKey("characters.id", ondelete="CASCADE"), nullable=False)
    provider: Mapped[str] = mapped_column(String(48), default="manual_glb", nullable=False)
    glb_storage_key: Mapped[str] = mapped_column(String(512), nullable=False)
    optimized_glb_storage_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    texture_storage_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    preview_storage_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    validation_report: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    is_valid: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    character: Mapped["Character"] = relationship(
        "Character",
        back_populates="models",
        foreign_keys=[character_id],
    )


class CharacterAnimation(Base):
    __tablename__ = "animations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    character_id: Mapped[str] = mapped_column(String(36), ForeignKey("characters.id", ondelete="CASCADE"), nullable=False)
    model_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("models.id", ondelete="CASCADE"), nullable=True)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), default="procedural_transform", nullable=False)
    clip_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    compatible_morphologies: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    duration_seconds: Mapped[float] = mapped_column(Float, default=2.5, nullable=False)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    character: Mapped["Character"] = relationship("Character", back_populates="animations")


class ProcessingJob(Base):
    __tablename__ = "processing_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    drawing_id: Mapped[str] = mapped_column(String(36), ForeignKey("drawings.id", ondelete="CASCADE"), nullable=False)
    character_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("characters.id", ondelete="SET NULL"), nullable=True)
    state: Mapped[str] = mapped_column(String(40), default=JobState.UPLOADED.value, index=True, nullable=False)
    current_step_detail: Mapped[str] = mapped_column(String(255), default="Imagem recebida pelo servidor.", nullable=False)
    celery_task_id: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    provider_name: Mapped[str] = mapped_column(String(48), default="manual_glb", nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    logs: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    drawing: Mapped["Drawing"] = relationship("Drawing", back_populates="jobs")
    character: Mapped[Optional["Character"]] = relationship("Character", back_populates="jobs")


class ApiUsage(Base):
    __tablename__ = "api_usage"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    project_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True)
    job_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("processing_jobs.id", ondelete="SET NULL"), nullable=True)
    provider_name: Mapped[str] = mapped_column(String(48), nullable=False)
    operation: Mapped[str] = mapped_column(String(80), nullable=False)
    credits_used: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    request_status: Mapped[str] = mapped_column(String(32), default="not_executed", nullable=False)
    details: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AdminAuditLog(Base):
    __tablename__ = "admin_audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    actor_email: Mapped[str] = mapped_column(String(255), nullable=False)
    action: Mapped[str] = mapped_column(String(120), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
