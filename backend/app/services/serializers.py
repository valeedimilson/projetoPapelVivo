from __future__ import annotations

from typing import List, Optional

from app.models.entities import Character, CharacterAnimation, CharacterModel3D, Drawing, ProcessingJob
from app.schemas.api_schemas import (
    AnimationOut,
    ArticulatedPartOut,
    CharacterOut,
    DrawingOut,
    Model3DOut,
    ProcessingJobOut,
)
from app.services.storage import get_storage


def serialize_articulated_parts(drawing: Drawing) -> List[ArticulatedPartOut]:
    storage = get_storage()
    meta = drawing.segmentation_metadata or {}
    raw_parts = meta.get("articulated_parts") or []
    out: List[ArticulatedPartOut] = []
    for item in raw_parts:
        if not isinstance(item, dict):
            continue
        storage_key = item.get("storage_key")
        cutout_url = storage.get_temporary_url(storage_key) if storage_key else None
        out.append(
            ArticulatedPartOut(
                part_id=str(item.get("part_id", "part")),
                semantic_label=str(item.get("semantic_label", "body")),
                display_name=item.get("display_name"),
                side=item.get("side"),
                bbox_norm=list(item.get("bbox_norm") or [0.0, 0.0, 1.0, 1.0]),
                pivot_norm=list(item.get("pivot_norm") or [0.5, 0.5]),
                z_layer=int(item.get("z_layer", 0)),
                cutout_url=cutout_url,
            )
        )
    return out


def serialize_drawing(drawing: Drawing) -> DrawingOut:
    storage = get_storage()
    latest_job_id: Optional[str] = None
    if drawing.jobs:
        sorted_jobs = sorted(drawing.jobs, key=lambda j: j.created_at, reverse=True)
        latest_job_id = sorted_jobs[0].id

    character_id: Optional[str] = drawing.characters[0].id if drawing.characters else None
    meta = drawing.segmentation_metadata or {}
    ready_3d_key = meta.get("ready_for_3d_storage_key")

    return DrawingOut(
        id=drawing.id,
        project_id=drawing.project_id,
        title=drawing.title,
        author_nickname=drawing.author_nickname,
        original_filename=drawing.original_filename,
        mime_type=drawing.mime_type,
        file_size_bytes=drawing.file_size_bytes,
        width=drawing.width,
        height=drawing.height,
        quality_score=drawing.quality_score,
        status=drawing.status,
        original_url=storage.get_temporary_url(drawing.original_storage_key),
        corrected_url=(
            storage.get_temporary_url(drawing.corrected_storage_key) if drawing.corrected_storage_key else None
        ),
        segmented_url=(
            storage.get_temporary_url(drawing.segmented_storage_key) if drawing.segmented_storage_key else None
        ),
        mask_url=storage.get_temporary_url(drawing.mask_storage_key) if drawing.mask_storage_key else None,
        preview_url=storage.get_temporary_url(drawing.preview_storage_key) if drawing.preview_storage_key else None,
        ready_for_3d_url=storage.get_temporary_url(ready_3d_key) if ready_3d_key else None,
        articulated_parts=serialize_articulated_parts(drawing),
        segmentation_metadata=meta,
        expires_at=drawing.expires_at,
        created_at=drawing.created_at,
        latest_job_id=latest_job_id,
        character_id=character_id,
    )


def serialize_model_3d(model: CharacterModel3D) -> Model3DOut:
    storage = get_storage()
    return Model3DOut(
        id=model.id,
        character_id=model.character_id,
        provider=model.provider,
        glb_url=storage.get_temporary_url(model.glb_storage_key),
        optimized_glb_url=(
            storage.get_temporary_url(model.optimized_glb_storage_key) if model.optimized_glb_storage_key else None
        ),
        file_size_bytes=model.file_size_bytes,
        validation_report=model.validation_report or {},
        is_valid=model.is_valid,
        created_at=model.created_at,
    )


def serialize_animation(anim: CharacterAnimation) -> AnimationOut:
    return AnimationOut(
        id=anim.id,
        character_id=anim.character_id,
        model_id=anim.model_id,
        code=anim.code,
        label=anim.label,
        source_type=anim.source_type,
        clip_name=anim.clip_name,
        compatible_morphologies=anim.compatible_morphologies or [],
        duration_seconds=anim.duration_seconds,
        is_enabled=anim.is_enabled,
    )


def serialize_character(character: Character) -> CharacterOut:
    storage = get_storage()
    latest_job_id: Optional[str] = None
    candidate_jobs = character.jobs or (character.drawing.jobs if character.drawing else [])
    if candidate_jobs:
        sorted_jobs = sorted(candidate_jobs, key=lambda j: j.created_at, reverse=True)
        latest_job_id = sorted_jobs[0].id

    active_model_out = serialize_model_3d(character.active_model) if character.active_model else None
    enabled_or_all_anims = [serialize_animation(a) for a in character.animations]

    return CharacterOut(
        id=character.id,
        drawing_id=character.drawing_id,
        project_id=character.project_id,
        name=character.name,
        description=character.description,
        morphology_profile=character.morphology_profile,
        render_mode=character.render_mode,
        status=character.status,
        visual_preservation_score=character.visual_preservation_score,
        is_public_showcase=character.is_public_showcase,
        has_mindar_target=bool(character.mindar_target_storage_key),
        mindar_target_url=(
            storage.get_temporary_url(character.mindar_target_storage_key)
            if character.mindar_target_storage_key
            else None
        ),
        mindar_target_generated_at=character.mindar_target_generated_at,
        drawing=serialize_drawing(character.drawing),
        active_model=active_model_out,
        animations=enabled_or_all_anims,
        latest_job_id=latest_job_id,
        created_at=character.created_at,
        updated_at=character.updated_at,
    )


def serialize_job(job: ProcessingJob) -> ProcessingJobOut:
    return ProcessingJobOut(
        id=job.id,
        drawing_id=job.drawing_id,
        character_id=job.character_id,
        state=job.state,
        current_step_detail=job.current_step_detail,
        provider_name=job.provider_name,
        error_message=job.error_message,
        logs=job.logs or [],
        started_at=job.started_at,
        completed_at=job.completed_at,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )
