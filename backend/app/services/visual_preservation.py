from __future__ import annotations

import io
from typing import Any, Dict

import numpy as np
from PIL import Image


def evaluate_visual_preservation(
    segmented_png_bytes: bytes,
    glb_validation_report: Dict[str, Any],
    provider_name: str,
) -> Dict[str, Any]:
    """
    Avalia o grau de preservação da identidade visual do desenho original frente ao modelo 3D:
    - Não considera a geração 3D bem-sucedida apenas porque existe um arquivo GLB.
    - Verifica presença de texturas mapeadas (modelos sem textura perdem as cores do aluno).
    - Compara a proporção (largura / altura) da silhueta original do aluno com a bounding box
      do modelo 3D importado.
    - Recomenda automaticamente o Fallback 2.5D Articulado caso o escore fique abaixo de 0.60.
    """
    if provider_name in {"hybrid_2_5d_builder", "2.5d_fallback"}:
        return {
            "score": 1.0,
            "aspect_ratio_match": 1.0,
            "has_preserved_textures": True,
            "recommend_2_5d_fallback": False,
            "verdict": "fiel_ao_desenho",
            "explanation": "Textura original do aluno preservada integralmente na geometria híbrida.",
        }

    rgba = np.asarray(Image.open(io.BytesIO(segmented_png_bytes)).convert("RGBA"))
    alpha = rgba[:, :, 3]
    ys, xs = np.where(alpha > 25)
    if len(xs) > 0 and len(ys) > 0:
        draw_w = float(xs.max() - xs.min() + 1)
        draw_h = float(ys.max() - ys.min() + 1)
    else:
        draw_h, draw_w = float(rgba.shape[0]), float(rgba.shape[1])

    drawing_aspect = draw_w / max(draw_h, 1.0)

    bbox = glb_validation_report.get("bounding_box", {})
    dims = bbox.get("dimensions", [1.0, 1.0, 1.0])
    if isinstance(dims, list) and len(dims) >= 2:
        model_w = float(dims[0])
        model_h = max(float(dims[1]), 0.001)
        model_aspect = model_w / model_h
    else:
        model_aspect = drawing_aspect

    ratio_diff = abs(drawing_aspect - model_aspect) / max(drawing_aspect, model_aspect, 0.1)
    aspect_score = max(0.2, 1.0 - ratio_diff)

    has_textures = bool(glb_validation_report.get("has_textures", False))
    texture_score = 1.0 if has_textures else 0.30

    final_score = round(0.55 * texture_score + 0.45 * aspect_score, 3)
    recommend_fallback = final_score < 0.60 or not has_textures

    if recommend_fallback:
        verdict = "divergencia_detectada"
        explanation = (
            "O modelo GLB apresenta divergência de proporção ou ausência de texturas do desenho original. "
            "Recomenda-se avaliar o modo Fallback 2.5D Articulado para preservar a arte do aluno."
        )
    else:
        verdict = "compativel"
        explanation = "Proporções e texturas compatíveis com a silhueta do desenho original."

    return {
        "score": final_score,
        "drawing_aspect_ratio": round(drawing_aspect, 3),
        "model_aspect_ratio": round(model_aspect, 3),
        "aspect_ratio_match": round(aspect_score, 3),
        "has_preserved_textures": has_textures,
        "recommend_2_5d_fallback": recommend_fallback,
        "verdict": verdict,
        "explanation": explanation,
    }
