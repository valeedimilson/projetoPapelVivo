from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models.entities import (
    Character,
    CharacterAnimation,
    CharacterModel3D,
    Drawing,
    JobState,
    ProcessingJob,
    RenderMode,
)
from app.services.animation_catalog import resolve_animations_for_character
from app.services.glb_validator import validate_and_inspect_glb
from app.services.image_pipeline import preprocess_and_segment_drawing
from app.services.storage import get_storage
from app.workers.celery_app import celery_app


def _append_job_log(job: ProcessingJob, state: JobState, detail: str) -> None:
    now_iso = datetime.now(timezone.utc).isoformat()
    logs = list(job.logs or [])
    logs.append({"timestamp": now_iso, "state": state.value, "detail": detail})
    job.state = state.value
    job.current_step_detail = detail
    job.logs = logs
    job.updated_at = datetime.now(timezone.utc)


@celery_app.task(name="app.workers.tasks.process_drawing_image_task")
def process_drawing_image_task(job_id: str) -> Dict[str, Any]:
    """
    Worker de imagem:
    Executa pré-processamento OpenCV (perspectiva, ruído, iluminação) e separação
    do fundo do papel, salvando os artefatos separados no storage e avançando a
    tarefa para WAITING_FOR_MODEL (ou mantendo READY caso o personagem já esteja em fallback 2.5D com target).
    """
    storage = get_storage()
    db: Session = SessionLocal()
    try:
        job = db.get(ProcessingJob, job_id)
        if job is None:
            return {"status": "job_not_found", "job_id": job_id}

        drawing = db.get(Drawing, job.drawing_id)
        if drawing is None:
            _append_job_log(job, JobState.FAILED, "Desenho associado não encontrado.")
            job.error_message = "Desenho inexistente."
            db.commit()
            return {"status": "failed"}

        job.started_at = datetime.now(timezone.utc)
        _append_job_log(
            job,
            JobState.PROCESSING_IMAGE,
            "Corrigindo perspectiva, iluminação e reduzindo ruído com OpenCV...",
        )
        drawing.status = JobState.PROCESSING_IMAGE.value
        db.commit()

        raw_bytes = storage.read_bytes(drawing.original_storage_key)
        result = preprocess_and_segment_drawing(raw_bytes)

        corrected_key = f"corrected/{drawing.id}.png"
        storage.save_bytes(corrected_key, result["corrected_png"], "image/png")
        preview_key = f"previews/{drawing.id}.webp"
        storage.save_bytes(preview_key, result["preview_webp"], "image/webp")

        drawing.corrected_storage_key = corrected_key
        drawing.preview_storage_key = preview_key

        _append_job_log(
            job,
            JobState.SEGMENTING,
            "Separando o personagem do fundo da folha e mapeando regiões estruturais...",
        )
        drawing.status = JobState.SEGMENTING.value
        db.commit()

        mask_key = f"masks/{drawing.id}.png"
        segmented_key = f"segmented/{drawing.id}.png"
        storage.save_bytes(mask_key, result["mask_png"], "image/png")
        storage.save_bytes(segmented_key, result["segmented_png"], "image/png")

        drawing.mask_storage_key = mask_key
        drawing.segmented_storage_key = segmented_key
        drawing.segmentation_metadata = result["metadata"]

        character = db.get(Character, job.character_id) if job.character_id else None
        if character and character.render_mode == RenderMode.FALLBACK_2_5D.value and character.mindar_target_storage_key:
            next_state = JobState.READY
            detail = "Imagem processada e personagem 2.5D pronto para Realidade Aumentada."
        else:
            next_state = JobState.WAITING_FOR_MODEL
            detail = (
                "Pré-processamento e recorte concluídos. Aguardando importação do modelo 3D (.glb) "
                "ou ativação do modo híbrido 2.5D."
            )

        drawing.status = next_state.value
        if character:
            character.status = next_state.value
            # Garante catálogo inicial de animações compatíveis com a morfologia
            if not character.animations:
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

        _append_job_log(job, next_state, detail)
        db.commit()
        return {"status": next_state.value, "job_id": job.id}
    except Exception as exc:
        db.rollback()
        job = db.get(ProcessingJob, job_id)
        if job is not None:
            job.error_message = str(exc)
            _append_job_log(job, JobState.FAILED, f"Falha no processamento da imagem: {exc}")
            if job.character_id:
                char = db.get(Character, job.character_id)
                if char:
                    char.status = JobState.FAILED.value
            db.commit()
        raise
    finally:
        db.close()


@celery_app.task(name="app.workers.tasks.validate_and_finalize_model_task")
def validate_and_finalize_model_task(job_id: str, model_id: str) -> Dict[str, Any]:
    """
    Worker 3D:
    Valida malha, texturas, materiais, esqueleto, animações e bounding box do GLB,
    prepara metadados de otimização mobile e atualiza catálogo de animações do personagem.
    """
    settings = get_settings()
    storage = get_storage()
    db: Session = SessionLocal()
    try:
        job = db.get(ProcessingJob, job_id)
        model_3d = db.get(CharacterModel3D, model_id)
        if job is None or model_3d is None:
            return {"status": "not_found"}

        character = db.get(Character, model_3d.character_id)
        if character is None:
            return {"status": "character_not_found"}

        _append_job_log(
            job,
            JobState.VALIDATING_MODEL,
            "Inspecionando estrutura glTF 2.0 (malhas, texturas, esqueleto, animações e escala)...",
        )
        character.status = JobState.VALIDATING_MODEL.value
        db.commit()

        glb_bytes = storage.read_bytes(model_3d.glb_storage_key)
        report = validate_and_inspect_glb(glb_bytes, max_size_mb=settings.MAX_GLB_UPLOAD_MB)

        model_3d.validation_report = report
        model_3d.is_valid = True

        _append_job_log(
            job,
            JobState.OPTIMIZING,
            f"Calibrando escala AR ({report['recommended_ar_scale']}x) e perfil mobile ({report['mobile_performance_tier']})...",
        )
        character.status = JobState.OPTIMIZING.value
        model_3d.optimized_glb_storage_key = model_3d.glb_storage_key
        db.commit()

        # Atualiza vínculo ativo e reconstrói animações compatíveis com morfologia + clips embutidos
        character.active_model_id = model_3d.id
        character.render_mode = RenderMode.GLB_3D.value

        db.query(CharacterAnimation).filter(CharacterAnimation.character_id == character.id).delete()
        resolved_anims = resolve_animations_for_character(
            character.morphology_profile,
            embedded_animations=report.get("embedded_animations", []),
        )
        for anim_def in resolved_anims:
            db.add(
                CharacterAnimation(
                    character_id=character.id,
                    model_id=model_3d.id,
                    code=anim_def["code"],
                    label=anim_def["label"],
                    source_type=anim_def["source_type"],
                    clip_name=anim_def["clip_name"],
                    compatible_morphologies=anim_def["compatible_morphologies"],
                    duration_seconds=anim_def["duration_seconds"],
                    is_enabled=anim_def["is_enabled"],
                )
            )

        if character.mindar_target_storage_key:
            final_state = JobState.READY
            detail = "Modelo 3D validado e target MindAR pronto para Realidade Aumentada!"
            job.completed_at = datetime.now(timezone.utc)
        else:
            final_state = JobState.GENERATING_TARGET
            detail = (
                "Modelo 3D validado com sucesso! Falta apenas gerar ou enviar o arquivo de reconhecimento "
                "MindAR (.mind) para ativar o rastreamento na câmera."
            )

        character.status = final_state.value
        drawing = db.get(Drawing, character.drawing_id)
        if drawing:
            drawing.status = final_state.value

        _append_job_log(job, final_state, detail)
        db.commit()
        return {"status": final_state.value, "model_id": model_3d.id}
    except Exception as exc:
        db.rollback()
        job = db.get(ProcessingJob, job_id)
        model_3d = db.get(CharacterModel3D, model_id)
        if model_3d is not None:
            model_3d.is_valid = False
            model_3d.validation_report = {"viewer_compatible": False, "error": str(exc)}
        if job is not None:
            job.error_message = str(exc)
            _append_job_log(job, JobState.FAILED, f"Falha na validação do modelo GLB: {exc}")
            if job.character_id:
                char = db.get(Character, job.character_id)
                if char:
                    char.status = JobState.FAILED.value
        db.commit()
        raise
    finally:
        db.close()


def dispatch_task_safely(celery_task, *args):
    """
    Enfileira a tarefa no broker Celery/Redis em produção; caso o broker não esteja
    acessível em ambiente local sem Docker, executa imediatamente de forma síncrona
    para não bloquear nem simular progresso falso.
    """
    settings = get_settings()
    if settings.CELERY_TASK_ALWAYS_EAGER:
        return celery_task.apply(args=args)
    try:
        return celery_task.delay(*args)
    except Exception:
        return celery_task.apply(args=args)
