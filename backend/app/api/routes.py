from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import io
import json
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from PIL import Image, ImageDraw
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin, record_admin_audit
from app.core.config import get_settings
from app.core.database import SessionLocal, get_db
from app.core.security import create_access_token, verify_password, verify_signed_file_token
from app.models.entities import (
    AdminAuditLog,
    ApiUsage,
    Character,
    CharacterAnimation,
    CharacterModel3D,
    Drawing,
    JobState,
    MorphologyProfile,
    ProcessingJob,
    Project,
    RenderMode,
    User,
    new_uuid,
)
from app.providers.generation_providers import list_provider_statuses
from app.schemas.api_schemas import (
    ARTargetOut,
    AdminAuditLogOut,
    AdminSummaryOut,
    AnimationOut,
    AnimationToggleRequest,
    ApiUsageOut,
    CharacterCreateRequest,
    CharacterOut,
    CharacterUpdateRequest,
    DrawingOut,
    DrawingReprocessRequest,
    DrawingUploadResponse,
    LoginRequest,
    ProcessingJobOut,
    ProjectCreateRequest,
    ProjectOut,
    ProviderStatusOut,
    TokenResponse,
)
from app.services.animation_catalog import resolve_animations_for_character
from app.services.glb_validator import build_textured_card_glb, validate_and_inspect_glb
from app.services.image_pipeline import validate_uploaded_image
from app.services.serializers import (
    serialize_animation,
    serialize_articulated_parts,
    serialize_character,
    serialize_drawing,
    serialize_job,
)
from app.services.storage import get_storage, guess_content_type
from app.workers.tasks import (
    dispatch_task_safely,
    process_drawing_image_task,
    validate_and_finalize_model_task,
)

router = APIRouter()

VALID_MORPHOLOGIES = {m.value for m in MorphologyProfile}
VALID_RENDER_MODES = {r.value for r in RenderMode}


@router.get("/health")
def healthcheck(db: Session = Depends(get_db)):
    db.execute(func.count(User.id))
    return {
        "status": "healthy",
        "service": "Desenho Vivo AR API",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


# ==============================================================================
# Autenticação Administrativa
# ==============================================================================


@router.post("/auth/login", response_model=TokenResponse)
def admin_login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.strip().lower()).first()
    if user is None or not user.is_active or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="E-mail ou senha inválidos.",
        )
    token = create_access_token(subject=user.email, role=user.role)
    record_admin_audit(db, user.email, "admin_login", "user", user.id)
    return TokenResponse(access_token=token, email=user.email, role=user.role)


@router.get("/auth/me")
def get_me(current_admin: User = Depends(get_current_admin)):
    return {"id": current_admin.id, "email": current_admin.email, "role": current_admin.role}


# ==============================================================================
# Entrega Segura de Arquivos com URL Temporária Assinada (HMAC)
# ==============================================================================


@router.get("/files/{token}/{storage_key:path}")
def serve_signed_file(token: str, storage_key: str):
    clean_key = storage_key.lstrip("/\\").replace("\\", "/")
    if not verify_signed_file_token(clean_key, token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="URL temporária expirada ou assinatura inválida.",
        )
    storage = get_storage()
    try:
        content = storage.read_bytes(clean_key)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Arquivo não encontrado.") from exc

    media_type = guess_content_type(clean_key)
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Cache-Control": "private, max-age=300",
            "Access-Control-Allow-Origin": "*",
        },
    )


# ==============================================================================
# Desenhos (Etapa 1 — Recebimento, Upload e Reutilização)
# ==============================================================================


@router.post("/drawings", response_model=DrawingUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_or_reuse_drawing(
    title: str = Form(default="Meu Desenho Vivo"),
    character_name: Optional[str] = Form(default=None),
    author_nickname: Optional[str] = Form(default=None),
    morphology_profile: str = Form(default=MorphologyProfile.HUMANOID.value),
    project_id: Optional[str] = Form(default=None),
    reuse_drawing_id: Optional[str] = Form(default=None),
    file: Optional[UploadFile] = File(default=None),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    storage = get_storage()

    if morphology_profile not in VALID_MORPHOLOGIES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Perfil de morfologia inválido. Opções: {sorted(VALID_MORPHOLOGIES)}",
        )

    if project_id:
        project = db.get(Project, project_id)
        if project is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Projeto não encontrado.")
        retention_days = project.retention_days
    else:
        retention_days = settings.DEFAULT_DRAWING_RETENTION_DAYS

    if reuse_drawing_id:
        source_drawing = db.get(Drawing, reuse_drawing_id)
        if source_drawing is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Desenho anterior não encontrado.")
        raw_bytes = storage.read_bytes(source_drawing.original_storage_key)
        original_filename = source_drawing.original_filename
    elif file is not None:
        raw_bytes = await file.read()
        original_filename = file.filename or "desenho.png"
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Envie um arquivo de imagem ou informe reuse_drawing_id.",
        )

    try:
        validated = validate_uploaded_image(raw_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    drawing_id = new_uuid()
    original_key = f"originals/{drawing_id}.png"
    storage.save_bytes(original_key, validated.normalized_png_bytes, "image/png")

    clean_title = (title or "Meu Desenho").strip()[:160]
    clean_char_name = (character_name or clean_title).strip()[:160]
    clean_nick = author_nickname.strip()[:80] if author_nickname else None

    drawing = Drawing(
        id=drawing_id,
        project_id=project_id,
        title=clean_title,
        author_nickname=clean_nick,
        original_filename=original_filename[:255],
        mime_type="image/png",
        file_size_bytes=len(validated.normalized_png_bytes),
        width=validated.width,
        height=validated.height,
        quality_score=validated.quality_score,
        original_storage_key=original_key,
        status=JobState.UPLOADED.value,
        expires_at=datetime.now(timezone.utc) + timedelta(days=retention_days),
    )
    db.add(drawing)
    db.flush()

    character = Character(
        drawing_id=drawing.id,
        project_id=project_id,
        name=clean_char_name,
        morphology_profile=morphology_profile,
        render_mode=RenderMode.GLB_3D.value,
        status=JobState.UPLOADED.value,
        is_public_showcase=True,
    )
    db.add(character)
    db.flush()

    now_iso = datetime.now(timezone.utc).isoformat()
    job = ProcessingJob(
        drawing_id=drawing.id,
        character_id=character.id,
        state=JobState.UPLOADED.value,
        current_step_detail="Imagem recebida e validada com sucesso.",
        provider_name="manual_glb",
        logs=[{"timestamp": now_iso, "state": JobState.UPLOADED.value, "detail": "Imagem recebida e validada."}],
    )
    db.add(job)
    db.commit()

    # Dispara o pipeline real de pré-processamento e segmentação
    dispatch_task_safely(process_drawing_image_task, job.id)

    db.expire_all()
    db.refresh(drawing)
    return DrawingUploadResponse(
        drawing=serialize_drawing(drawing),
        character_id=character.id,
        job_id=job.id,
    )


@router.get("/drawings", response_model=List[DrawingOut])
def list_drawings(
    project_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    query = db.query(Drawing)
    if project_id:
        query = query.filter(Drawing.project_id == project_id)
    drawings = query.order_by(Drawing.created_at.desc()).limit(limit).all()
    return [serialize_drawing(d) for d in drawings]


@router.get("/drawings/{drawing_id}", response_model=DrawingOut)
def get_drawing(drawing_id: str, db: Session = Depends(get_db)):
    drawing = db.get(Drawing, drawing_id)
    if drawing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Desenho não encontrado.")
    return serialize_drawing(drawing)


@router.post("/drawings/{drawing_id}/reprocess", response_model=DrawingOut)
def reprocess_drawing_segmentation(
    drawing_id: str,
    payload: DrawingReprocessRequest,
    db: Session = Depends(get_db),
):
    """
    Fase 2 — Reprocessamento assistido:
    Permite ajustar os 4 cantos de perspectiva da folha, a sensibilidade de remoção de fundo
    e as caixas/pivôs semânticos das partes articuláveis do personagem (cabeça, tronco, braços,
    pernas, asas, tentáculos, cauda, olhos ou estruturas customizadas).
    """
    drawing = db.get(Drawing, drawing_id)
    if drawing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Desenho não encontrado.")

    if payload.perspective_corners_norm is not None:
        if len(payload.perspective_corners_norm) != 4 or any(
            len(pt) != 2 for pt in payload.perspective_corners_norm
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="perspective_corners_norm deve conter exatamente 4 pontos [x, y] normalizados.",
            )

    character = drawing.characters[0] if drawing.characters else None
    if payload.morphology_profile is not None:
        if payload.morphology_profile not in VALID_MORPHOLOGIES:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Morfologia inválida.")
        if character is not None:
            character.morphology_profile = payload.morphology_profile
            embedded = (
                character.active_model.validation_report.get("embedded_animations", [])
                if character.active_model and character.active_model.validation_report
                else []
            )
            db.query(CharacterAnimation).filter(CharacterAnimation.character_id == character.id).delete()
            for anim_def in resolve_animations_for_character(
                character.morphology_profile, embedded_animations=embedded
            ):
                db.add(
                    CharacterAnimation(
                        character_id=character.id,
                        model_id=character.active_model_id,
                        code=anim_def["code"],
                        label=anim_def["label"],
                        source_type=anim_def["source_type"],
                        clip_name=anim_def["clip_name"],
                        compatible_morphologies=anim_def["compatible_morphologies"],
                        duration_seconds=anim_def["duration_seconds"],
                        is_enabled=anim_def["is_enabled"],
                    )
                )

    job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.drawing_id == drawing.id)
        .order_by(ProcessingJob.created_at.desc())
        .first()
    )
    if job is None:
        job = ProcessingJob(
            drawing_id=drawing.id,
            character_id=character.id if character else None,
            state=JobState.PROCESSING_IMAGE.value,
            current_step_detail="Iniciando reprocessamento assistido da imagem...",
            provider_name="manual_glb",
            logs=[],
        )
        db.add(job)
    db.commit()

    custom_parts_raw = (
        [p.model_dump() for p in payload.articulated_parts] if payload.articulated_parts else None
    )

    dispatch_task_safely(
        process_drawing_image_task,
        job.id,
        payload.perspective_corners_norm,
        custom_parts_raw,
        payload.bg_sensitivity,
    )
    db.expire_all()
    db.refresh(drawing)
    return serialize_drawing(drawing)


@router.delete("/drawings/{drawing_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_drawing(
    drawing_id: str,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    drawing = db.get(Drawing, drawing_id)
    if drawing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Desenho não encontrado.")

    storage = get_storage()
    keys_to_clean = [
        drawing.original_storage_key,
        drawing.corrected_storage_key,
        drawing.segmented_storage_key,
        drawing.mask_storage_key,
        drawing.preview_storage_key,
    ]
    for char in drawing.characters:
        if char.mindar_target_storage_key:
            keys_to_clean.append(char.mindar_target_storage_key)
        for m in char.models:
            keys_to_clean.extend([m.glb_storage_key, m.optimized_glb_storage_key, m.texture_storage_key])

    for key in keys_to_clean:
        if key:
            storage.delete(key)

    db.delete(drawing)
    db.commit()
    record_admin_audit(db, current_admin.email, "delete_drawing", "drawing", drawing_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ==============================================================================
# Personagens, Modelos GLB, Animações e Alvos MindAR
# ==============================================================================


@router.post("/characters", response_model=CharacterOut, status_code=status.HTTP_201_CREATED)
def create_character(payload: CharacterCreateRequest, db: Session = Depends(get_db)):
    drawing = db.get(Drawing, payload.drawing_id)
    if drawing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Desenho base não encontrado.")
    if payload.morphology_profile not in VALID_MORPHOLOGIES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Morfologia inválida.")

    character = Character(
        drawing_id=drawing.id,
        project_id=payload.project_id or drawing.project_id,
        name=payload.name.strip(),
        description=payload.description,
        morphology_profile=payload.morphology_profile,
        render_mode=RenderMode.GLB_3D.value,
        is_public_showcase=payload.is_public_showcase,
        status=JobState.WAITING_FOR_MODEL.value,
    )
    db.add(character)
    db.flush()

    for anim_def in resolve_animations_for_character(character.morphology_profile):
        db.add(
            CharacterAnimation(
                character_id=character.id,
                code=anim_def["code"],
                label=anim_def["label"],
                source_type=anim_def["source_type"],
                clip_name=anim_def["clip_name"],
                compatible_morphologies=anim_def["compatible_morphologies"],
                duration_seconds=anim_def["duration_seconds"],
                is_enabled=anim_def["is_enabled"],
            )
        )

    db.commit()
    db.refresh(character)
    return serialize_character(character)


@router.get("/characters", response_model=List[CharacterOut])
def list_characters(
    showcase_only: bool = Query(default=False),
    project_id: Optional[str] = Query(default=None),
    ids: Optional[str] = Query(default=None, description="Lista de UUIDs separados por vírgula"),
    limit: int = Query(default=60, ge=1, le=200),
    db: Session = Depends(get_db),
):
    query = db.query(Character)
    if showcase_only:
        query = query.filter(Character.is_public_showcase.is_(True))
    if project_id:
        query = query.filter(Character.project_id == project_id)
    if ids:
        id_list = [item.strip() for item in ids.split(",") if item.strip()]
        if id_list:
            query = query.filter(Character.id.in_(id_list))
    characters = query.order_by(Character.created_at.desc()).limit(limit).all()
    return [serialize_character(c) for c in characters]


@router.get("/characters/{character_id}", response_model=CharacterOut)
def get_character(character_id: str, db: Session = Depends(get_db)):
    character = db.get(Character, character_id)
    if character is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Personagem não encontrado.")
    return serialize_character(character)


@router.patch("/characters/{character_id}", response_model=CharacterOut)
def update_character(
    character_id: str,
    payload: CharacterUpdateRequest,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    character = db.get(Character, character_id)
    if character is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Personagem não encontrado.")

    if payload.name is not None:
        character.name = payload.name.strip()
    if payload.description is not None:
        character.description = payload.description
    if payload.is_public_showcase is not None:
        character.is_public_showcase = payload.is_public_showcase
    if payload.visual_preservation_score is not None:
        character.visual_preservation_score = payload.visual_preservation_score

    if payload.morphology_profile is not None:
        if payload.morphology_profile not in VALID_MORPHOLOGIES:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Morfologia inválida.")
        character.morphology_profile = payload.morphology_profile
        embedded = (
            character.active_model.validation_report.get("embedded_animations", [])
            if character.active_model and character.active_model.validation_report
            else []
        )
        db.query(CharacterAnimation).filter(CharacterAnimation.character_id == character.id).delete()
        for anim_def in resolve_animations_for_character(character.morphology_profile, embedded_animations=embedded):
            db.add(
                CharacterAnimation(
                    character_id=character.id,
                    model_id=character.active_model_id,
                    code=anim_def["code"],
                    label=anim_def["label"],
                    source_type=anim_def["source_type"],
                    clip_name=anim_def["clip_name"],
                    compatible_morphologies=anim_def["compatible_morphologies"],
                    duration_seconds=anim_def["duration_seconds"],
                    is_enabled=anim_def["is_enabled"],
                )
            )

    if payload.render_mode is not None:
        if payload.render_mode not in VALID_RENDER_MODES:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Modo de renderização inválido.")
        character.render_mode = payload.render_mode
        # Se ativar fallback 2.5D, o modelo 3D externo deixa de bloquear o fluxo
        if payload.render_mode == RenderMode.FALLBACK_2_5D.value:
            character.status = (
                JobState.READY.value if character.mindar_target_storage_key else JobState.GENERATING_TARGET.value
            )

    db.commit()
    db.refresh(character)
    record_admin_audit(
        db,
        current_admin.email,
        "update_character",
        "character",
        character.id,
        payload.model_dump(exclude_none=True),
    )
    return serialize_character(character)


@router.post("/characters/{character_id}/model", response_model=CharacterOut)
async def import_character_glb_model(
    character_id: str,
    file: UploadFile = File(...),
    provider: str = Form(default="manual_glb"),
    visual_preservation_score: Optional[float] = Form(default=None),
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """
    Importação manual de modelo GLB externo (Tripo Studio, Meshy, Hunyuan3D, Blender)
    com inspeção técnica real de malha, texturas, esqueleto, animações e dimensões.
    """
    settings = get_settings()
    storage = get_storage()

    character = db.get(Character, character_id)
    if character is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Personagem não encontrado.")

    raw_glb = await file.read()
    try:
        validate_and_inspect_glb(raw_glb, max_size_mb=settings.MAX_GLB_UPLOAD_MB)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    model_id = new_uuid()
    glb_key = f"glb/{character.id}/{model_id}.glb"
    storage.save_bytes(glb_key, raw_glb, "model/gltf-binary")

    model_record = CharacterModel3D(
        id=model_id,
        character_id=character.id,
        provider=provider,
        glb_storage_key=glb_key,
        file_size_bytes=len(raw_glb),
        is_valid=False,
    )
    db.add(model_record)

    if visual_preservation_score is not None:
        character.visual_preservation_score = max(0.0, min(1.0, visual_preservation_score))

    # Reaproveita o último job do personagem ou cria um novo job rastreável
    job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.character_id == character.id)
        .order_by(ProcessingJob.created_at.desc())
        .first()
    )
    if job is None:
        job = ProcessingJob(
            drawing_id=character.drawing_id,
            character_id=character.id,
            state=JobState.VALIDATING_MODEL.value,
            current_step_detail="Iniciando validação do modelo GLB importado...",
            provider_name=provider,
            logs=[],
        )
        db.add(job)

    # Registra uso gratuito (custo $0.00) na tabela api_usage para rastreabilidade completa
    db.add(
        ApiUsage(
            project_id=character.project_id,
            job_id=job.id,
            provider_name=provider,
            operation="manual_glb_import",
            credits_used=0.0,
            estimated_cost_usd=0.0,
            request_status="succeeded",
            details={"filename": file.filename or "model.glb", "bytes": len(raw_glb)},
        )
    )
    db.commit()

    dispatch_task_safely(validate_and_finalize_model_task, job.id, model_record.id)

    db.expire_all()
    db.refresh(character)
    record_admin_audit(
        db,
        current_admin.email,
        "import_glb_model",
        "character",
        character.id,
        {"model_id": model_record.id, "bytes": len(raw_glb), "provider": provider},
    )
    return serialize_character(character)


@router.post("/characters/{character_id}/activate-25d-fallback", response_model=CharacterOut)
def activate_articulated_25d_fallback(
    character_id: str,
    db: Session = Depends(get_db),
):
    """
    Fase 2 — Mecanismo de Fallback 2.5D Articulado:
    Ativa a representação 2.5D com partes separadas e animação por transformações nos pivôs,
    garantindo 100% de fidelidade à identidade visual do desenho original sem depender de GLB externo.
    """
    character = db.get(Character, character_id)
    if character is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Personagem não encontrado.")

    character.render_mode = RenderMode.FALLBACK_2_5D.value
    character.visual_preservation_score = 1.0
    next_state = JobState.READY.value if character.mindar_target_storage_key else JobState.GENERATING_TARGET.value
    character.status = next_state
    if character.drawing:
        character.drawing.status = next_state

    db.commit()
    db.refresh(character)
    return serialize_character(character)


@router.post("/characters/{character_id}/generate-hybrid-glb", response_model=CharacterOut)
def generate_preserved_hybrid_glb(
    character_id: str,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """
    Mecanismo híbrido 2.5D/3D de preservação máxima da identidade visual:
    Gera um arquivo GLB binário real com volume tridimensional texturizado diretamente
    com o recorte segmentado do desenho original do aluno (100% fiel aos traços e cores).
    """
    storage = get_storage()
    character = db.get(Character, character_id)
    if character is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Personagem não encontrado.")

    drawing = character.drawing
    tex_key = drawing.segmented_storage_key or drawing.corrected_storage_key or drawing.original_storage_key
    tex_bytes = storage.read_bytes(tex_key)
    glb_bytes = build_textured_card_glb(tex_bytes, character_name=character.name)

    model_id = new_uuid()
    glb_key = f"glb/{character.id}/{model_id}_hybrid.glb"
    storage.save_bytes(glb_key, glb_bytes, "model/gltf-binary")

    model_record = CharacterModel3D(
        id=model_id,
        character_id=character.id,
        provider="hybrid_2_5d_builder",
        glb_storage_key=glb_key,
        file_size_bytes=len(glb_bytes),
        is_valid=False,
    )
    db.add(model_record)
    character.visual_preservation_score = 1.0

    job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.character_id == character.id)
        .order_by(ProcessingJob.created_at.desc())
        .first()
    )
    if job is None:
        job = ProcessingJob(
            drawing_id=character.drawing_id,
            character_id=character.id,
            state=JobState.VALIDATING_MODEL.value,
            current_step_detail="Gerando modelo híbrido fiel ao desenho original...",
            provider_name="hybrid_2_5d_builder",
            logs=[],
        )
        db.add(job)
    db.commit()

    dispatch_task_safely(validate_and_finalize_model_task, job.id, model_record.id)
    db.expire_all()
    db.refresh(character)
    record_admin_audit(
        db,
        current_admin.email,
        "generate_hybrid_glb",
        "character",
        character.id,
        {"model_id": model_record.id},
    )
    return serialize_character(character)


@router.get("/characters/{character_id}/animations", response_model=List[AnimationOut])
def get_character_animations(
    character_id: str,
    enabled_only: bool = Query(default=True),
    db: Session = Depends(get_db),
):
    character = db.get(Character, character_id)
    if character is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Personagem não encontrado.")
    anims = character.animations
    if enabled_only:
        anims = [a for a in anims if a.is_enabled]
    return [serialize_animation(a) for a in anims]


@router.patch("/characters/{character_id}/animations/{animation_id}", response_model=AnimationOut)
def toggle_character_animation(
    character_id: str,
    animation_id: str,
    payload: AnimationToggleRequest,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    anim = (
        db.query(CharacterAnimation)
        .filter(CharacterAnimation.id == animation_id, CharacterAnimation.character_id == character_id)
        .first()
    )
    if anim is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Animação não encontrada.")
    anim.is_enabled = payload.is_enabled
    db.commit()
    db.refresh(anim)
    record_admin_audit(
        db,
        current_admin.email,
        "toggle_animation",
        "animation",
        anim.id,
        {"code": anim.code, "is_enabled": anim.is_enabled},
    )
    return serialize_animation(anim)


@router.get("/characters/{character_id}/ar-target", response_model=ARTargetOut)
def get_character_ar_target(character_id: str, db: Session = Depends(get_db)):
    storage = get_storage()
    character = db.get(Character, character_id)
    if character is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Personagem não encontrado.")

    drawing = character.drawing
    ref_key = drawing.corrected_storage_key or drawing.original_storage_key
    seg_key = drawing.segmented_storage_key or ref_key

    glb_url: Optional[str] = None
    if character.active_model:
        glb_key = character.active_model.optimized_glb_storage_key or character.active_model.glb_storage_key
        glb_url = storage.get_temporary_url(glb_key)

    enabled_anims = [serialize_animation(a) for a in character.animations if a.is_enabled]

    return ARTargetOut(
        character_id=character.id,
        character_name=character.name,
        has_target_file=bool(character.mindar_target_storage_key),
        mindar_target_url=(
            storage.get_temporary_url(character.mindar_target_storage_key)
            if character.mindar_target_storage_key
            else None
        ),
        reference_image_url=storage.get_temporary_url(ref_key),
        render_mode=character.render_mode,
        morphology_profile=character.morphology_profile,
        glb_url=glb_url,
        segmented_texture_url=storage.get_temporary_url(seg_key),
        articulated_parts=serialize_articulated_parts(drawing),
        animations=enabled_anims,
        generated_at=character.mindar_target_generated_at,
    )


@router.post("/characters/{character_id}/ar-target", response_model=ARTargetOut)
async def upload_character_ar_target(
    character_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """
    Salva o arquivo binário .mind (gerado pelo compilador oficial MindAR a partir da folha
    original ou enviado pelo administrador) e promove o personagem para READY quando o modelo
    (3D GLB ou fallback 2.5D) já estiver disponível.
    """
    settings = get_settings()
    storage = get_storage()

    character = db.get(Character, character_id)
    if character is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Personagem não encontrado.")

    target_bytes = await file.read()
    max_bytes = settings.MAX_MINDAR_UPLOAD_MB * 1024 * 1024
    if len(target_bytes) < 32:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Arquivo .mind inválido ou vazio.",
        )
    if len(target_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Arquivo .mind excede o limite de {settings.MAX_MINDAR_UPLOAD_MB} MB.",
        )

    target_key = f"mindar-targets/{character.id}.mind"
    storage.save_bytes(target_key, target_bytes, "application/octet-stream")

    now = datetime.now(timezone.utc)
    character.mindar_target_storage_key = target_key
    character.mindar_target_generated_at = now

    has_renderable_asset = (
        character.active_model_id is not None or character.render_mode == RenderMode.FALLBACK_2_5D.value
    )

    job = (
        db.query(ProcessingJob)
        .filter(ProcessingJob.character_id == character.id)
        .order_by(ProcessingJob.created_at.desc())
        .first()
    )

    if has_renderable_asset:
        character.status = JobState.READY.value
        if character.drawing:
            character.drawing.status = JobState.READY.value
        if job:
            logs = list(job.logs or [])
            logs.append(
                {
                    "timestamp": now.isoformat(),
                    "state": JobState.READY.value,
                    "detail": "Arquivo de reconhecimento MindAR (.mind) vinculado. Personagem pronto para AR!",
                }
            )
            job.state = JobState.READY.value
            job.current_step_detail = "Personagem pronto para Realidade Aumentada!"
            job.logs = logs
            job.completed_at = now

    db.commit()
    return get_character_ar_target(character_id, db)


# ==============================================================================
# Tarefas de Processamento (Polling + Server-Sent Events)
# ==============================================================================


@router.get("/jobs", response_model=List[ProcessingJobOut])
def list_jobs(
    state: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    query = db.query(ProcessingJob)
    if state:
        query = query.filter(ProcessingJob.state == state)
    jobs = query.order_by(ProcessingJob.created_at.desc()).limit(limit).all()
    return [serialize_job(j) for j in jobs]


@router.get("/jobs/{job_id}", response_model=ProcessingJobOut)
def get_job(job_id: str, db: Session = Depends(get_db)):
    job = db.get(ProcessingJob, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tarefa não encontrada.")
    return serialize_job(job)


@router.get("/jobs/{job_id}/stream")
async def stream_job_events(job_id: str):
    """
    Server-Sent Events (SSE) transmitindo o estado real da tarefa no banco de dados.
    Encerra o stream automaticamente quando a tarefa atinge READY ou FAILED.
    """
    with SessionLocal() as check_db:
        exists = check_db.get(ProcessingJob, job_id)
        if exists is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tarefa não encontrada.")

    async def event_generator():
        last_signature = ""
        for _ in range(300):  # Até ~5 minutos por conexão SSE antes de reconexão automática do EventSource
            with SessionLocal() as session:
                job = session.get(ProcessingJob, job_id)
                if job is None:
                    break
                payload = serialize_job(job).model_dump(mode="json")
                sig = f"{job.state}:{len(job.logs or [])}:{job.updated_at.isoformat()}"
                if sig != last_signature:
                    last_signature = sig
                    yield f"data: {json.dumps(payload)}\n\n"
                if job.state in {JobState.READY.value, JobState.FAILED.value}:
                    break
            await asyncio.sleep(1.0)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ==============================================================================
# Painel Administrativo, Projetos, Provedores, Retenção e Demonstração Inicial
# ==============================================================================


@router.get("/admin/summary", response_model=AdminSummaryOut)
def get_admin_summary(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    total_projects = db.query(func.count(Project.id)).scalar() or 0
    total_drawings = db.query(func.count(Drawing.id)).scalar() or 0
    total_characters = db.query(func.count(Character.id)).scalar() or 0
    waiting_count = (
        db.query(func.count(Character.id))
        .filter(Character.status == JobState.WAITING_FOR_MODEL.value)
        .scalar()
        or 0
    )
    ready_count = (
        db.query(func.count(Character.id)).filter(Character.status == JobState.READY.value).scalar() or 0
    )
    failed_jobs = (
        db.query(func.count(ProcessingJob.id))
        .filter(ProcessingJob.state == JobState.FAILED.value)
        .scalar()
        or 0
    )
    total_cost = db.query(func.sum(ApiUsage.estimated_cost_usd)).scalar() or 0.0

    providers = [
        ProviderStatusOut(
            provider_id=p.provider_id,
            display_name=p.display_name,
            is_available=p.is_available,
            is_configured=p.is_configured,
            requires_paid_api=p.requires_paid_api,
            privacy_policy_accepted=p.privacy_policy_accepted,
            status_label=p.status_label,
            message=p.message,
        )
        for p in list_provider_statuses()
    ]

    return AdminSummaryOut(
        total_projects=total_projects,
        total_drawings=total_drawings,
        total_characters=total_characters,
        waiting_for_model_count=waiting_count,
        ready_characters_count=ready_count,
        failed_jobs_count=failed_jobs,
        total_api_cost_usd=round(float(total_cost), 4),
        providers=providers,
    )


@router.get("/admin/providers", response_model=List[ProviderStatusOut])
def get_providers_status():
    return [
        ProviderStatusOut(
            provider_id=p.provider_id,
            display_name=p.display_name,
            is_available=p.is_available,
            is_configured=p.is_configured,
            requires_paid_api=p.requires_paid_api,
            privacy_policy_accepted=p.privacy_policy_accepted,
            status_label=p.status_label,
            message=p.message,
        )
        for p in list_provider_statuses()
    ]


@router.get("/admin/projects", response_model=List[ProjectOut])
def list_projects(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return db.query(Project).order_by(Project.created_at.desc()).all()


@router.post("/admin/projects", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreateRequest,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    project = Project(
        name=payload.name.strip(),
        description=payload.description,
        school_class=payload.school_class,
        access_code=payload.access_code,
        owner_id=current_admin.id,
        retention_days=payload.retention_days,
        external_ai_allowed=payload.external_ai_allowed,
        allowed_providers=payload.allowed_providers,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    record_admin_audit(db, current_admin.email, "create_project", "project", project.id, {"name": project.name})
    return project


@router.get("/admin/api-usage", response_model=List[ApiUsageOut])
def list_api_usage(
    limit: int = Query(default=100, ge=1, le=500),
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return db.query(ApiUsage).order_by(ApiUsage.created_at.desc()).limit(limit).all()


@router.get("/admin/audit-logs", response_model=List[AdminAuditLogOut])
def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=500),
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return db.query(AdminAuditLog).order_by(AdminAuditLog.created_at.desc()).limit(limit).all()


@router.post("/admin/retention/cleanup")
def cleanup_expired_drawings(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """Executa política de retenção e privacidade removendo desenhos cuja data de expiração venceu."""
    now = datetime.now(timezone.utc)
    expired = db.query(Drawing).filter(Drawing.expires_at.is_not(None), Drawing.expires_at < now).all()
    storage = get_storage()
    removed_count = 0

    for drawing in expired:
        for key in [
            drawing.original_storage_key,
            drawing.corrected_storage_key,
            drawing.segmented_storage_key,
            drawing.mask_storage_key,
            drawing.preview_storage_key,
        ]:
            if key:
                storage.delete(key)
        db.delete(drawing)
        removed_count += 1

    db.commit()
    record_admin_audit(
        db,
        current_admin.email,
        "retention_cleanup",
        "drawing",
        None,
        {"removed_count": removed_count},
    )
    return {"removed_drawings": removed_count, "executed_at": now.isoformat()}


@router.post("/admin/seed-demo", response_model=CharacterOut, status_code=status.HTTP_201_CREATED)
def create_sample_educational_character(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """
    Gera um personagem demonstrativo completo (folha ilustrada rica em pontos de interesse para
    MindAR + modelo GLB 3D híbrido validado) para facilitar testes imediatos em sala de aula.
    """
    storage = get_storage()

    # Desenha uma folha rica em detalhes assimétricos (excelente para keypoints do MindAR!)
    canvas = Image.new("RGB", (800, 1000), (252, 250, 244))
    draw = ImageDraw.Draw(canvas)

    # Moldura assimétrica com marcadores de canto variados para alto contraste de feature points
    draw.rectangle([30, 30, 770, 970], outline=(45, 55, 72), width=6)
    draw.polygon([(45, 45), (125, 45), (45, 125)], fill=(239, 68, 68))
    draw.ellipse([665, 45, 750, 130], fill=(59, 130, 246), outline=(29, 78, 216), width=4)
    draw.rectangle([48, 875, 135, 952], fill=(16, 185, 129), outline=(4, 120, 87), width=4)
    draw.polygon([(705, 865), (755, 950), (655, 950)], fill=(245, 158, 11))

    # Personagem desenhado estilo canetinha escolar ("Robô Guardião da Floresta")
    # Antena
    draw.line([(400, 150), (400, 225)], fill=(30, 41, 59), width=10)
    draw.ellipse([376, 112, 424, 160], fill=(250, 204, 21), outline=(30, 41, 59), width=6)
    # Cabeça
    draw.rounded_rectangle([270, 225, 530, 420], radius=36, fill=(96, 165, 250), outline=(30, 41, 59), width=8)
    # Olhos expressivos assimétricos e sorriso
    draw.ellipse([315, 275, 375, 335], fill=(255, 255, 255), outline=(30, 41, 59), width=6)
    draw.ellipse([338, 295, 360, 317], fill=(15, 23, 42))
    draw.ellipse([425, 270, 492, 337], fill=(255, 255, 255), outline=(30, 41, 59), width=6)
    draw.ellipse([448, 294, 472, 318], fill=(15, 23, 42))
    draw.arc([340, 335, 460, 395], start=10, end=170, fill=(30, 41, 59), width=8)

    # Corpo colorido com emblema de folha/estrela
    draw.rounded_rectangle([245, 435, 555, 715], radius=40, fill=(52, 211, 153), outline=(30, 41, 59), width=8)
    draw.polygon(
        [(400, 490), (425, 548), (488, 548), (436, 585), (456, 645), (400, 608), (344, 645), (364, 585), (312, 548), (375, 548)],
        fill=(251, 191, 36),
        outline=(30, 41, 59),
    )

    # Braços
    draw.line([(245, 495), (145, 415)], fill=(249, 115, 22), width=26)
    draw.ellipse([115, 385, 170, 440], fill=(251, 146, 60), outline=(30, 41, 59), width=6)
    draw.line([(555, 495), (655, 575)], fill=(249, 115, 22), width=26)
    draw.ellipse([630, 550, 685, 605], fill=(251, 146, 60), outline=(30, 41, 59), width=6)

    # Pernas
    draw.rounded_rectangle([300, 715, 370, 865], radius=18, fill=(129, 140, 248), outline=(30, 41, 59), width=7)
    draw.rounded_rectangle([430, 715, 500, 865], radius=18, fill=(129, 140, 248), outline=(30, 41, 59), width=7)

    buf = io.BytesIO()
    canvas.save(buf, format="PNG", optimize=True)
    png_bytes = buf.getvalue()

    drawing_id = new_uuid()
    original_key = f"originals/{drawing_id}.png"
    storage.save_bytes(original_key, png_bytes, "image/png")

    drawing = Drawing(
        id=drawing_id,
        title="Robô Guardião do Papel (Exemplo Imprimível)",
        author_nickname="Turma 5º Ano",
        original_filename="robo_guardiao_demo.png",
        mime_type="image/png",
        file_size_bytes=len(png_bytes),
        width=800,
        height=1000,
        quality_score=0.96,
        original_storage_key=original_key,
        status=JobState.UPLOADED.value,
        expires_at=datetime.now(timezone.utc) + timedelta(days=365),
    )
    db.add(drawing)
    db.flush()

    character = Character(
        drawing_id=drawing.id,
        name="Robô Guardião do Papel",
        description="Personagem demonstrativo pronto para visualização 3D, impressão da folha e teste de AR.",
        morphology_profile=MorphologyProfile.HUMANOID.value,
        render_mode=RenderMode.GLB_3D.value,
        visual_preservation_score=1.0,
        is_public_showcase=True,
        status=JobState.UPLOADED.value,
    )
    db.add(character)
    db.flush()

    job = ProcessingJob(
        drawing_id=drawing.id,
        character_id=character.id,
        state=JobState.UPLOADED.value,
        current_step_detail="Criando personagem demonstrativo...",
        provider_name="hybrid_2_5d_builder",
        logs=[],
    )
    db.add(job)
    db.commit()

    dispatch_task_safely(process_drawing_image_task, job.id)
    db.expire_all()
    db.refresh(drawing)

    tex_key = drawing.segmented_storage_key or drawing.original_storage_key
    glb_bytes = build_textured_card_glb(storage.read_bytes(tex_key), character_name=character.name)

    model_id = new_uuid()
    glb_key = f"glb/{character.id}/{model_id}_demo.glb"
    storage.save_bytes(glb_key, glb_bytes, "model/gltf-binary")

    model_record = CharacterModel3D(
        id=model_id,
        character_id=character.id,
        provider="manual_glb",
        glb_storage_key=glb_key,
        file_size_bytes=len(glb_bytes),
        is_valid=False,
    )
    db.add(model_record)
    db.commit()

    dispatch_task_safely(validate_and_finalize_model_task, job.id, model_record.id)
    db.expire_all()
    db.refresh(character)
    record_admin_audit(db, current_admin.email, "seed_demo_character", "character", character.id)
    return serialize_character(character)
