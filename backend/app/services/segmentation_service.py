from __future__ import annotations

import io
import os
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image


PART_LABELS_PT: Dict[str, str] = {
    "head": "Cabeça",
    "body": "Corpo / Tronco",
    "left_arm": "Braço Esquerdo",
    "right_arm": "Braço Direito",
    "left_leg": "Perna Esquerda",
    "right_leg": "Perna Direita",
    "wings": "Asa / Estrutura Alada",
    "eyes": "Olhos / Expressão",
    "tail": "Cauda",
    "tentacles": "Tentáculo",
    "custom_structure": "Estrutura Específica",
}


class SAM2AssistedAdapter:
    """
    Adaptador preparado para integração futura com SAM 2 (Segment Anything Model 2)
    para refinamento assistido de máscaras por clique/caixa.
    Importante: SAM 2 gera máscaras geométricas a partir de prompts visuais e NÃO
    infere automaticamente a semântica anatômica das partes; a rotulagem semântica
    permanece sob controle da morfologia e do editor assistido.
    """

    def get_status(self) -> Dict[str, Any]:
        endpoint = os.environ.get("SAM2_ENDPOINT_URL", "").strip()
        return {
            "engine": "sam2_assisted_adapter",
            "is_configured": bool(endpoint),
            "auto_semantic_labeling": False,
            "message": (
                "Endpoint SAM 2 configurado para refinamento assistido."
                if endpoint
                else "Modo CPU local ativo (decomposição morfológica + editor visual assistido; SAM 2 não configurado)."
            ),
        }


def _character_bounds(alpha_mask: np.ndarray) -> Tuple[int, int, int, int]:
    h, w = alpha_mask.shape[:2]
    ys, xs = np.where(alpha_mask > 25)
    if len(xs) == 0 or len(ys) == 0:
        return 0, 0, w, h
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


def _make_part_spec(
    part_id: str,
    label: str,
    rx0: float,
    ry0: float,
    rx1: float,
    ry1: float,
    rpx: float,
    rpy: float,
    z_layer: int,
    bounds: Tuple[int, int, int, int],
    img_wh: Tuple[int, int],
    side: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Converte coordenadas relativas ao bounding-box do personagem (0..1)
    para coordenadas normalizadas na imagem completa (0..1).
    """
    bx0, by0, bx1, by1 = bounds
    bw = max(1, bx1 - bx0)
    bh = max(1, by1 - by0)
    w, h = img_wh

    x0 = max(0.0, min(1.0, (bx0 + rx0 * bw) / w))
    y0 = max(0.0, min(1.0, (by0 + ry0 * bh) / h))
    x1 = max(x0 + 0.02, min(1.0, (bx0 + rx1 * bw) / w))
    y1 = max(y0 + 0.02, min(1.0, (by0 + ry1 * bh) / h))

    px = max(x0, min(x1, (bx0 + rpx * bw) / w))
    py = max(y0, min(y1, (by0 + rpy * bh) / h))

    return {
        "part_id": part_id,
        "semantic_label": label,
        "display_name": PART_LABELS_PT.get(label, label),
        "side": side,
        "bbox_norm": [round(x0, 4), round(y0, 4), round(x1 - x0, 4), round(y1 - y0, 4)],
        "pivot_norm": [round(px, 4), round(py, 4)],
        "z_layer": z_layer,
    }


def propose_character_parts(
    alpha_mask: np.ndarray,
    morphology_profile: str = "humanoid",
) -> List[Dict[str, Any]]:
    """
    Propõe partes articuláveis iniciais adaptadas ao perfil morfológico do desenho
    (sem assumir anatomia humana universal). Mantém apenas regiões que efetivamente
    contenham traços/pixels do personagem na máscara alfa.
    """
    h, w = alpha_mask.shape[:2]
    bounds = _character_bounds(alpha_mask)
    img_wh = (w, h)

    candidates: List[Dict[str, Any]] = []

    if morphology_profile == "humanoid":
        candidates = [
            _make_part_spec("head", "head", 0.18, 0.00, 0.82, 0.34, 0.50, 0.32, 2, bounds, img_wh),
            _make_part_spec("left_arm", "left_arm", 0.00, 0.26, 0.27, 0.68, 0.25, 0.33, 3, bounds, img_wh, side="left"),
            _make_part_spec("right_arm", "right_arm", 0.73, 0.26, 1.00, 0.68, 0.75, 0.33, 3, bounds, img_wh, side="right"),
            _make_part_spec("left_leg", "left_leg", 0.16, 0.68, 0.50, 1.00, 0.36, 0.70, 1, bounds, img_wh, side="left"),
            _make_part_spec("right_leg", "right_leg", 0.50, 0.68, 0.84, 1.00, 0.64, 0.70, 1, bounds, img_wh, side="right"),
            _make_part_spec("body", "body", 0.22, 0.30, 0.78, 0.72, 0.50, 0.52, 0, bounds, img_wh),
        ]
    elif morphology_profile == "winged":
        candidates = [
            _make_part_spec("wing_left", "wings", 0.00, 0.12, 0.34, 0.76, 0.32, 0.42, -1, bounds, img_wh, side="left"),
            _make_part_spec("wing_right", "wings", 0.66, 0.12, 1.00, 0.76, 0.68, 0.42, -1, bounds, img_wh, side="right"),
            _make_part_spec("head", "head", 0.28, 0.00, 0.72, 0.32, 0.50, 0.30, 2, bounds, img_wh),
            _make_part_spec("tail", "tail", 0.32, 0.72, 0.68, 1.00, 0.50, 0.74, -1, bounds, img_wh),
            _make_part_spec("body", "body", 0.28, 0.28, 0.72, 0.76, 0.50, 0.50, 0, bounds, img_wh),
        ]
    elif morphology_profile == "quadruped":
        candidates = [
            _make_part_spec("head", "head", 0.00, 0.00, 0.36, 0.52, 0.32, 0.42, 2, bounds, img_wh),
            _make_part_spec("tail", "tail", 0.76, 0.10, 1.00, 0.58, 0.78, 0.42, -1, bounds, img_wh),
            _make_part_spec("front_legs", "left_leg", 0.10, 0.60, 0.46, 1.00, 0.28, 0.62, 1, bounds, img_wh, side="left"),
            _make_part_spec("hind_legs", "right_leg", 0.52, 0.60, 0.88, 1.00, 0.70, 0.62, 1, bounds, img_wh, side="right"),
            _make_part_spec("body", "body", 0.20, 0.26, 0.82, 0.66, 0.50, 0.48, 0, bounds, img_wh),
        ]
    elif morphology_profile == "tentacle":
        candidates = [
            _make_part_spec("head", "head", 0.12, 0.00, 0.88, 0.48, 0.50, 0.44, 2, bounds, img_wh),
            _make_part_spec("tentacle_1", "tentacles", 0.00, 0.45, 0.26, 1.00, 0.16, 0.47, 1, bounds, img_wh, side="left"),
            _make_part_spec("tentacle_2", "tentacles", 0.25, 0.45, 0.50, 1.00, 0.38, 0.47, 1, bounds, img_wh, side="left"),
            _make_part_spec("tentacle_3", "tentacles", 0.50, 0.45, 0.75, 1.00, 0.62, 0.47, 1, bounds, img_wh, side="right"),
            _make_part_spec("tentacle_4", "tentacles", 0.74, 0.45, 1.00, 1.00, 0.84, 0.47, 1, bounds, img_wh, side="right"),
            _make_part_spec("body", "body", 0.20, 0.36, 0.80, 0.58, 0.50, 0.46, 0, bounds, img_wh),
        ]
    else:
        # 'floating' e '2.5d_puppet': não força membros humanos; destaca expressão/olhos superiores e corpo principal
        candidates = [
            _make_part_spec("eyes_zone", "eyes", 0.22, 0.12, 0.78, 0.40, 0.50, 0.26, 2, bounds, img_wh),
            _make_part_spec("body", "body", 0.00, 0.00, 1.00, 1.00, 0.50, 0.55, 0, bounds, img_wh),
        ]

    # Filtra partes vazias (só mantém partes que possuem pixels reais do desenho na máscara)
    valid_parts: List[Dict[str, Any]] = []
    total_fg = max(1, int(np.count_nonzero(alpha_mask > 30)))

    for spec in candidates:
        bx, by, bw_n, bh_n = spec["bbox_norm"]
        x0 = max(0, int(round(bx * w)))
        y0 = max(0, int(round(by * h)))
        x1 = min(w, max(x0 + 1, int(round((bx + bw_n) * w))))
        y1 = min(h, max(y0 + 1, int(round((by + bh_n) * h))))

        region_fg = int(np.count_nonzero(alpha_mask[y0:y1, x0:x1] > 30))
        coverage = region_fg / float(total_fg)
        if spec["semantic_label"] == "body" or coverage >= 0.025:
            spec_copy = dict(spec)
            spec_copy["foreground_share"] = round(coverage, 4)
            valid_parts.append(spec_copy)

    if not any(p["semantic_label"] == "body" for p in valid_parts):
        valid_parts.append(_make_part_spec("body", "body", 0.0, 0.0, 1.0, 1.0, 0.5, 0.5, 0, bounds, img_wh))

    return valid_parts


def extract_articulated_part_cutouts(
    corrected_rgb: np.ndarray,
    alpha_mask: np.ndarray,
    parts: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], Dict[str, bytes]]:
    """
    Gera um recorte PNG RGBA em tela cheia (mesma proporção da folha corrigida, facilitando
    alinhamento exato de pivôs em UV 0..1 no Three.js!) para cada parte articulável:
    - Partes não-corpo (`head`, `left_arm`, `wings`, `tentacles`, etc.) reivindicam seus pixels
       com borda suavizada (feather) na articulação.
    - A camada base `body` retém seus próprios pixels MAIS todos os pixels do personagem não
      reivindicados por outras partes (com pequena margem de sobreposição na junta para evitar
      frestas brancas ao rotacionar braços/cabeça/asas!).
    Garantia: 100% dos traços do aluno permanecem visíveis na composição 2.5D!
    """
    h, w = alpha_mask.shape[:2]
    claimed_by_appendages = np.zeros((h, w), dtype=np.uint8)
    part_binaries: Dict[str, bytes] = {}
    enriched_parts: List[Dict[str, Any]] = []

    non_body_parts = [p for p in parts if p.get("semantic_label") != "body"]
    body_parts = [p for p in parts if p.get("semantic_label") == "body"]
    if not body_parts:
        body_parts = [
            {
                "part_id": "body",
                "semantic_label": "body",
                "display_name": "Corpo / Tronco",
                "side": None,
                "bbox_norm": [0.0, 0.0, 1.0, 1.0],
                "pivot_norm": [0.5, 0.5],
                "z_layer": 0,
            }
        ]

    # 1. Extrai apêndices / partes móveis (excluindo sobreposição mútua excessiva)
    for part in non_body_parts:
        part_id = str(part["part_id"])
        bx, by, bw_n, bh_n = part["bbox_norm"]
        x0 = max(0, int(round(bx * w)))
        y0 = max(0, int(round(by * h)))
        x1 = min(w, max(x0 + 2, int(round((bx + bw_n) * w))))
        y1 = min(h, max(y0 + 2, int(round((by + bh_n) * h))))

        box_mask = np.zeros((h, w), dtype=np.uint8)
        box_mask[y0:y1, x0:x1] = 255
        # Remove o que já foi reivindicado por apêndice de maior prioridade
        available_mask = cv2.bitwise_and(box_mask, cv2.bitwise_not(claimed_by_appendages))
        part_alpha = cv2.bitwise_and(alpha_mask, available_mask)

        if int(np.count_nonzero(part_alpha > 25)) < 25:
            continue

        # Registra área estrita (erodida em 4px para deixar overlap suave de junta com o corpo!)
        joint_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
        strict_core = cv2.erode(available_mask, joint_kernel, iterations=1)
        claimed_by_appendages = cv2.bitwise_or(claimed_by_appendages, strict_core)

        feathered_alpha = cv2.GaussianBlur(part_alpha, (5, 5), 0)
        rgba = np.dstack((corrected_rgb, feathered_alpha))
        buf = io.BytesIO()
        Image.fromarray(rgba, mode="RGBA").save(buf, format="PNG", optimize=True)
        part_binaries[part_id] = buf.getvalue()

        meta = dict(part)
        meta["has_cutout"] = True
        enriched_parts.append(meta)

    # 2. Camada base (body): recebe tudo que não está no núcleo estrito dos apêndices
    body_spec = dict(body_parts[0])
    body_id = str(body_spec.get("part_id") or "body")
    body_spec["part_id"] = body_id
    body_alpha = cv2.bitwise_and(alpha_mask, cv2.bitwise_not(claimed_by_appendages))
    if int(np.count_nonzero(body_alpha > 25)) < 25:
        body_alpha = alpha_mask.copy()

    body_alpha = cv2.GaussianBlur(body_alpha, (3, 3), 0)
    body_rgba = np.dstack((corrected_rgb, body_alpha))
    body_buf = io.BytesIO()
    Image.fromarray(body_rgba, mode="RGBA").save(body_buf, format="PNG", optimize=True)
    part_binaries[body_id] = body_buf.getvalue()

    body_spec["has_cutout"] = True
    enriched_parts.insert(0, body_spec)

    return enriched_parts, part_binaries
