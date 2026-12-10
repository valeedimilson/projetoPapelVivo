from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    email: str
    role: str


class LoginRequest(BaseModel):
    email: str
    password: str


class ProviderStatusOut(BaseModel):
    provider_id: str
    display_name: str
    is_available: bool
    is_configured: bool
    requires_paid_api: bool
    privacy_policy_accepted: bool
    status_label: str
    message: str


class ProjectCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    description: Optional[str] = None
    school_class: Optional[str] = Field(default=None, max_length=120)
    access_code: Optional[str] = Field(default=None, max_length=32)
    retention_days: int = Field(default=90, ge=1, le=3650)
    external_ai_allowed: bool = False
    allowed_providers: List[str] = Field(default_factory=lambda: ["manual_glb"])


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    description: Optional[str]
    school_class: Optional[str]
    access_code: Optional[str]
    retention_days: int
    external_ai_allowed: bool
    allowed_providers: List[str]
    created_at: datetime
    updated_at: datetime


class ArticulatedPartSpec(BaseModel):
    part_id: str = Field(..., min_length=1, max_length=64)
    semantic_label: str = Field(..., min_length=1, max_length=64)
    display_name: Optional[str] = None
    side: Optional[str] = None
    bbox_norm: List[float] = Field(..., min_length=4, max_length=4)
    pivot_norm: List[float] = Field(..., min_length=2, max_length=2)
    z_layer: int = 0


class ArticulatedPartOut(ArticulatedPartSpec):
    cutout_url: Optional[str] = None


class DrawingReprocessRequest(BaseModel):
    perspective_corners_norm: Optional[List[List[float]]] = None
    bg_sensitivity: float = Field(default=24.0, ge=5.0, le=90.0)
    morphology_profile: Optional[str] = None
    articulated_parts: Optional[List[ArticulatedPartSpec]] = None


class DrawingOut(BaseModel):
    id: str
    project_id: Optional[str]
    title: str
    author_nickname: Optional[str]
    original_filename: str
    mime_type: str
    file_size_bytes: int
    width: int
    height: int
    quality_score: float
    status: str
    original_url: str
    corrected_url: Optional[str]
    segmented_url: Optional[str]
    mask_url: Optional[str] = None
    preview_url: Optional[str]
    ready_for_3d_url: Optional[str] = None
    articulated_parts: List[ArticulatedPartOut] = Field(default_factory=list)
    segmentation_metadata: Dict[str, Any]
    expires_at: Optional[datetime]
    created_at: datetime
    latest_job_id: Optional[str] = None
    character_id: Optional[str] = None


class DrawingUploadResponse(BaseModel):
    drawing: DrawingOut
    character_id: str
    job_id: str


class CharacterCreateRequest(BaseModel):
    drawing_id: str
    name: str = Field(..., min_length=1, max_length=160)
    description: Optional[str] = None
    morphology_profile: str = "humanoid"
    project_id: Optional[str] = None
    is_public_showcase: bool = True


class CharacterUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=160)
    description: Optional[str] = None
    morphology_profile: Optional[str] = None
    render_mode: Optional[str] = None
    visual_preservation_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    is_public_showcase: Optional[bool] = None


class Model3DOut(BaseModel):
    id: str
    character_id: str
    provider: str
    glb_url: str
    optimized_glb_url: Optional[str]
    file_size_bytes: int
    validation_report: Dict[str, Any]
    is_valid: bool
    created_at: datetime


class AnimationOut(BaseModel):
    id: str
    character_id: str
    model_id: Optional[str]
    code: str
    label: str
    source_type: str
    clip_name: Optional[str]
    compatible_morphologies: List[str]
    duration_seconds: float
    is_enabled: bool


class AnimationToggleRequest(BaseModel):
    is_enabled: bool


class CharacterOut(BaseModel):
    id: str
    drawing_id: str
    project_id: Optional[str]
    name: str
    description: Optional[str]
    morphology_profile: str
    render_mode: str
    status: str
    visual_preservation_score: Optional[float]
    is_public_showcase: bool
    has_mindar_target: bool
    mindar_target_url: Optional[str]
    mindar_target_generated_at: Optional[datetime]
    drawing: DrawingOut
    active_model: Optional[Model3DOut]
    animations: List[AnimationOut]
    latest_job_id: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class ARTargetOut(BaseModel):
    character_id: str
    character_name: str
    has_target_file: bool
    mindar_target_url: Optional[str]
    reference_image_url: str
    render_mode: str
    morphology_profile: str
    glb_url: Optional[str]
    segmented_texture_url: Optional[str]
    articulated_parts: List[ArticulatedPartOut] = Field(default_factory=list)
    animations: List[AnimationOut]
    generated_at: Optional[datetime]


class ProcessingJobOut(BaseModel):
    id: str
    drawing_id: str
    character_id: Optional[str]
    state: str
    current_step_detail: str
    provider_name: str
    error_message: Optional[str]
    logs: List[Dict[str, Any]]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime


class ApiUsageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: Optional[str]
    job_id: Optional[str]
    provider_name: str
    operation: str
    credits_used: float
    estimated_cost_usd: float
    request_status: str
    details: Dict[str, Any]
    created_at: datetime


class AdminAuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    actor_email: str
    action: str
    resource_type: str
    resource_id: Optional[str]
    metadata_json: Dict[str, Any]
    created_at: datetime


class AdminSummaryOut(BaseModel):
    total_projects: int
    total_drawings: int
    total_characters: int
    waiting_for_model_count: int
    ready_characters_count: int
    failed_jobs_count: int
    total_api_cost_usd: float
    providers: List[ProviderStatusOut]
