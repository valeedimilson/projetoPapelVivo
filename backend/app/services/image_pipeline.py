from __future__ import annotations

from dataclasses import dataclass
import io
from typing import Any, Dict, List, Tuple

import cv2
import numpy as np
from PIL import Image, ImageOps

from app.core.config import get_settings


ALLOWED_IMAGE_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}

# Catálogo flexível de partes anatômicas e não-humanas preparado para segmentação assistida
SUPPORTED_PART_LABELS = [
    "head",
    "body",
    "left_arm",
    "right_arm",
    "left_leg",
    "right_leg",
    "wings",
    "eyes",
    "tail",
    "tentacles",
    "custom_structure",
]


@dataclass
class ValidatedImageInfo:
    width: int
    height: int
    mime_type: str
    quality_score: float
    normalized_png_bytes: bytes


def validate_uploaded_image(raw_bytes: bytes) -> ValidatedImageInfo:
    settings = get_settings()
    max_bytes = settings.MAX_IMAGE_UPLOAD_MB * 1024 * 1024
    if not raw_bytes:
        raise ValueError("O arquivo de imagem enviado está vazio.")
    if len(raw_bytes) > max_bytes:
        raise ValueError(f"A imagem excede o limite máximo de {settings.MAX_IMAGE_UPLOAD_MB} MB.")

    try:
        img = Image.open(io.BytesIO(raw_bytes))
        img.verify()
    except Exception as exc:
        raise ValueError("Arquivo inválido: envie uma imagem PNG, JPEG ou WEBP íntegra.") from exc

    img = Image.open(io.BytesIO(raw_bytes))
    fmt = (img.format or "").upper()
    if fmt not in ALLOWED_IMAGE_FORMATS:
        raise ValueError("Formato de imagem não suportado. Utilize PNG, JPEG ou WEBP.")

    img = ImageOps.exif_transpose(img)
    width, height = img.size
    if width < settings.MIN_IMAGE_WIDTH or height < settings.MIN_IMAGE_HEIGHT:
        raise ValueError(
            f"Resolução muito baixa ({width}x{height}). "
            f"Mínimo exigido: {settings.MIN_IMAGE_WIDTH}x{settings.MIN_IMAGE_HEIGHT}px."
        )

    rgb = img.convert("RGB")
    arr = np.asarray(rgb)
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)

    # Avaliação real de nitidez (variância do Laplaciano) e contraste (desvio padrão)
    laplacian_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    contrast_std = float(gray.std())

    sharpness_norm = min(1.0, laplacian_var / 250.0)
    contrast_norm = min(1.0, contrast_std / 55.0)
    quality_score = round(max(0.15, 0.55 * sharpness_norm + 0.45 * contrast_norm), 3)

    if contrast_std < 4.0:
        raise ValueError("A imagem enviada aparenta estar totalmente uniforme ou em branco.")

    out_buf = io.BytesIO()
    rgb.save(out_buf, format="PNG", optimize=True)

    return ValidatedImageInfo(
        width=width,
        height=height,
        mime_type=ALLOWED_IMAGE_FORMATS[fmt],
        quality_score=quality_score,
        normalized_png_bytes=out_buf.getvalue(),
    )


def _order_quad_points(pts: np.ndarray) -> np.ndarray:
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)]
    rect[2] = pts[np.argmax(s)]
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]
    rect[3] = pts[np.argmax(diff)]
    return rect


def _try_perspective_correction(bgr: np.ndarray) -> Tuple[np.ndarray, bool]:
    """
    Detecta bordas da folha de papel quando fotografada sobre mesa com contraste
    e aplica homografia (warpPerspective). Se a folha já ocupar o quadro inteiro,
    preserva a geometria original para não cortar o desenho.
    """
    h, w = bgr.shape[:2]
    img_area = float(h * w)

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blurred, 50, 150)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)[:5]

    for contour in contours:
        area = cv2.contourArea(contour)
        if area < 0.35 * img_area or area > 0.97 * img_area:
            continue
        peri = cv2.arcLength(contour, True)
        approx = cv2.approxPolyDP(contour, 0.02 * peri, True)
        if len(approx) == 4:
            rect = _order_quad_points(approx.reshape(4, 2).astype("float32"))
            (tl, tr, br, bl) = rect
            width_a = np.linalg.norm(br - bl)
            width_b = np.linalg.norm(tr - tl)
            max_w = max(int(width_a), int(width_b))

            height_a = np.linalg.norm(tr - br)
            height_b = np.linalg.norm(tl - bl)
            max_h = max(int(height_a), int(height_b))

            if max_w >= 320 and max_h >= 320:
                dst = np.array(
                    [[0, 0], [max_w - 1, 0], [max_w - 1, max_h - 1], [0, max_h - 1]],
                    dtype="float32",
                )
                matrix = cv2.getPerspectiveTransform(rect, dst)
                warped = cv2.warpPerspective(bgr, matrix, (max_w, max_h))
                return warped, True

    return bgr, False


def preprocess_and_segment_drawing(raw_bytes: bytes) -> Dict[str, Any]:
    """
    Executa o pipeline real de pré-processamento e separação de fundo em CPU:
    1. Correção de perspectiva da folha (quando detectada).
    2. Redução bilateral de ruído preservando traços de lápis/canetinha.
    3. Normalização suave de iluminação em espaço LAB (CLAHE).
    4. Remoção de fundo do papel claro gerando máscara alfa e recorte RGBA (usado
       também no modo híbrido/fallback 2.5D para preservar 100% da arte do aluno).
    5. Extração de regiões conectadas e metadados estruturais preparados para segmentação de partes.
    """
    pil_img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw_bytes))).convert("RGB")
    rgb = np.asarray(pil_img)
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

    # Limita dimensão máxima de trabalho em 1600px para equilíbrio entre qualidade e velocidade
    max_dim = max(bgr.shape[:2])
    if max_dim > 1600:
        scale = 1600.0 / max_dim
        bgr = cv2.resize(bgr, (int(bgr.shape[1] * scale), int(bgr.shape[0] * scale)), interpolation=cv2.INTER_AREA)

    warped_bgr, perspective_applied = _try_perspective_correction(bgr)

    # Redução de ruído preservando bordas do desenho colorido
    denoised = cv2.bilateralFilter(warped_bgr, d=7, sigmaColor=45, sigmaSpace=45)

    # Equalização suave no canal L para compensar sombras de celular sobre o papel
    lab = cv2.cvtColor(denoised, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8))
    l_enhanced = clahe.apply(l_chan)
    corrected_bgr = cv2.cvtColor(cv2.merge((l_enhanced, a_chan, b_chan)), cv2.COLOR_LAB2BGR)

    # Separação do desenho em relação ao fundo da folha (baseada na cor das bordas da folha + saturação/luminância)
    h, w = corrected_bgr.shape[:2]
    border_margin = max(4, min(h, w) // 25)
    top_strip = corrected_bgr[:border_margin, :, :]
    bottom_strip = corrected_bgr[h - border_margin :, :, :]
    left_strip = corrected_bgr[:, :border_margin, :]
    right_strip = corrected_bgr[:, w - border_margin :, :]
    border_pixels = np.concatenate(
        [
            top_strip.reshape(-1, 3),
            bottom_strip.reshape(-1, 3),
            left_strip.reshape(-1, 3),
            right_strip.reshape(-1, 3),
        ],
        axis=0,
    )
    paper_color_bgr = np.median(border_pixels, axis=0)

    diff = np.linalg.norm(corrected_bgr.astype(np.float32) - paper_color_bgr.astype(np.float32), axis=2)
    gray_corr = cv2.cvtColor(corrected_bgr, cv2.COLOR_BGR2GRAY)
    adaptive = cv2.adaptiveThreshold(
        gray_corr,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        25,
        8,
    )

    color_mask = (diff > 26.0).astype(np.uint8) * 255
    combined_mask = cv2.bitwise_or(color_mask, adaptive)

    # Limpeza morfológica e preenchimento de contornos internos do personagem
    morph_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    cleaned_mask = cv2.morphologyEx(combined_mask, cv2.MORPH_CLOSE, morph_kernel, iterations=2)
    cleaned_mask = cv2.morphologyEx(cleaned_mask, cv2.MORPH_OPEN, morph_kernel, iterations=1)

    contours, _ = cv2.findContours(cleaned_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filled_mask = np.zeros_like(cleaned_mask)
    min_component_area = max(120.0, 0.0015 * float(h * w))
    kept_regions: List[Dict[str, Any]] = []

    for idx, cnt in enumerate(sorted(contours, key=cv2.contourArea, reverse=True)):
        area = float(cv2.contourArea(cnt))
        if area < min_component_area:
            continue
        cv2.drawContours(filled_mask, [cnt], -1, 255, thickness=cv2.FILLED)
        x, y, bw, bh = cv2.boundingRect(cnt)
        if len(kept_regions) < 8:
            kept_regions.append(
                {
                    "region_id": f"region_{idx + 1}",
                    "semantic_label": "unassigned_part",
                    "bbox_norm": [
                        round(x / w, 4),
                        round(y / h, 4),
                        round(bw / w, 4),
                        round(bh / h, 4),
                    ],
                    "area_ratio": round(area / float(h * w), 4),
                }
            )

    # Caso o desenho cubra quase toda a folha sem fundo branco visível, garante máscara útil
    foreground_ratio = float(np.count_nonzero(filled_mask)) / float(h * w)
    if foreground_ratio < 0.01:
        filled_mask[:] = 255
        foreground_ratio = 1.0

    soft_alpha = cv2.GaussianBlur(filled_mask, (3, 3), 0)

    corrected_rgb = cv2.cvtColor(corrected_bgr, cv2.COLOR_BGR2RGB)
    rgba = np.dstack((corrected_rgb, soft_alpha))

    # Codifica artefatos PNG/WEBP separados
    corrected_pil = Image.fromarray(corrected_rgb)
    corrected_buf = io.BytesIO()
    corrected_pil.save(corrected_buf, format="PNG", optimize=True)

    mask_pil = Image.fromarray(soft_alpha)
    mask_buf = io.BytesIO()
    mask_pil.save(mask_buf, format="PNG", optimize=True)

    segmented_pil = Image.fromarray(rgba, mode="RGBA")
    segmented_buf = io.BytesIO()
    segmented_pil.save(segmented_buf, format="PNG", optimize=True)

    preview_pil = corrected_pil.copy()
    preview_pil.thumbnail((512, 512), Image.Resampling.LANCZOS)
    preview_buf = io.BytesIO()
    preview_pil.save(preview_buf, format="WEBP", quality=85)

    ys, xs = np.where(soft_alpha > 25)
    if len(xs) > 0 and len(ys) > 0:
        char_bbox = [
            round(float(xs.min()) / w, 4),
            round(float(ys.min()) / h, 4),
            round(float(xs.max() - xs.min() + 1) / w, 4),
            round(float(ys.max() - ys.min() + 1) / h, 4),
        ]
    else:
        char_bbox = [0.05, 0.05, 0.9, 0.9]

    segmentation_metadata: Dict[str, Any] = {
        "pipeline_version": "1.0-opencv-hybrid",
        "perspective_corrected": perspective_applied,
        "processed_width": w,
        "processed_height": h,
        "foreground_coverage": round(foreground_ratio, 4),
        "character_bbox_norm": char_bbox,
        "supported_part_taxonomy": SUPPORTED_PART_LABELS,
        "detected_regions": kept_regions,
        "background_removal_engine": "opencv_adaptive_paper_cutout",
        "rembg_ready": True,
        "sam2_assisted_ready": True,
    }

    return {
        "corrected_png": corrected_buf.getvalue(),
        "mask_png": mask_buf.getvalue(),
        "segmented_png": segmented_buf.getvalue(),
        "preview_webp": preview_buf.getvalue(),
        "metadata": segmentation_metadata,
    }
