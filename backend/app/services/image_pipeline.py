from __future__ import annotations

from dataclasses import dataclass
import importlib.util
import io
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageOps

from app.core.config import get_settings


ALLOWED_IMAGE_FORMATS = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}

# Taxonomia flexível que suporta anatomias humanas, animais, aladas, marinhas e imaginárias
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


def is_rembg_available() -> bool:
    return importlib.util.find_spec("rembg") is not None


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
    rect[0] = pts[np.argmin(s)]  # top-left
    rect[2] = pts[np.argmax(s)]  # bottom-right
    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)]  # top-right
    rect[3] = pts[np.argmax(diff)]  # bottom-left
    return rect


def warp_with_normalized_corners(
    bgr: np.ndarray, corners_norm: List[List[float]]
) -> Tuple[np.ndarray, List[List[float]]]:
    """
    Aplica retificação de perspectiva (homografia) a partir de 4 cantos normalizados [[x,y], ...].
    """
    h, w = bgr.shape[:2]
    pts = np.array([[c[0] * w, c[1] * h] for c in corners_norm], dtype="float32")
    rect = _order_quad_points(pts)
    (tl, tr, br, bl) = rect

    width_a = np.linalg.norm(br - bl)
    width_b = np.linalg.norm(tr - tl)
    max_w = max(320, int(max(width_a, width_b)))

    height_a = np.linalg.norm(tr - br)
    height_b = np.linalg.norm(tl - bl)
    max_h = max(320, int(max(height_a, height_b)))

    dst = np.array(
        [[0, 0], [max_w - 1, 0], [max_w - 1, max_h - 1], [0, max_h - 1]],
        dtype="float32",
    )
    matrix = cv2.getPerspectiveTransform(rect, dst)
    warped = cv2.warpPerspective(bgr, matrix, (max_w, max_h))
    ordered_norm = [[round(float(p[0]) / w, 4), round(float(p[1]) / h, 4)] for p in rect]
    return warped, ordered_norm


def detect_and_rectify_sheet(
    bgr: np.ndarray, manual_corners_norm: Optional[List[List[float]]] = None
) -> Tuple[np.ndarray, bool, List[List[float]]]:
    """
    Se manual_corners_norm (4 pontos [x, y] em 0..1) for informado, aplica homografia exata.
    Caso contrário, busca automaticamente as bordas da folha de papel via Canny + Otsu + approxPolyDP.
    """
    if manual_corners_norm and len(manual_corners_norm) == 4:
        warped, ordered = warp_with_normalized_corners(bgr, manual_corners_norm)
        return warped, True, ordered

    h, w = bgr.shape[:2]
    img_area = float(h * w)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)

    # Combina Canny e limiarização de Otsu (folha clara sobre mesa escura) para maior robustez
    edges_canny = cv2.Canny(blurred, 45, 145)
    _, otsu_paper = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    edges_otsu = cv2.Canny(otsu_paper, 50, 150)

    for edge_map in (edges_canny, edges_otsu):
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
        closed = cv2.morphologyEx(edge_map, cv2.MORPH_CLOSE, kernel, iterations=2)
        contours, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        contours = sorted(contours, key=cv2.contourArea, reverse=True)[:5]

        for contour in contours:
            area = cv2.contourArea(contour)
            if area < 0.30 * img_area or area > 0.97 * img_area:
                continue
            peri = cv2.arcLength(contour, True)
            approx = cv2.approxPolyDP(contour, 0.02 * peri, True)
            if len(approx) == 4 and cv2.isContourConvex(approx):
                pts = approx.reshape(4, 2)
                norm_pts = [[float(p[0]) / w, float(p[1]) / h] for p in pts]
                warped, ordered = warp_with_normalized_corners(bgr, norm_pts)
                return warped, True, ordered

    default_corners = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]
    return bgr, False, default_corners


def enhance_paper_illumination(bgr: np.ndarray) -> np.ndarray:
    """
    Compensa sombras irregulares de iluminação de sala de aula sobre a folha
    preservando a fidelidade cromática dos lápis de cor e canetinhas:
    1. Filtro bilateral que remove granulação de câmera mantendo bordas vivas.
    2. Divisão suave pelo envelope de iluminação de fundo estimado + CLAHE moderado em LAB.
    """
    denoised = cv2.bilateralFilter(bgr, d=7, sigmaColor=40, sigmaSpace=40)
    lab = cv2.cvtColor(denoised, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)

    # Estima gradiente lento de sombra na folha com kernel morfológico largo
    bg_kernel_size = max(31, (min(bgr.shape[:2]) // 12) | 1)
    bg_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (bg_kernel_size, bg_kernel_size))
    illumination_envelope = cv2.morphologyEx(l_chan, cv2.MORPH_CLOSE, bg_kernel)
    illumination_envelope = cv2.GaussianBlur(illumination_envelope, (0, 0), sigmaX=15)

    # Normaliza sombras mantendo contraste natural (mistura 55% compensado + 45% CLAHE)
    l_float = l_chan.astype(np.float32)
    env_float = np.maximum(illumination_envelope.astype(np.float32), 35.0)
    l_divided = np.clip((l_float / env_float) * 242.0, 0, 255).astype(np.uint8)

    clahe = cv2.createCLAHE(clipLimit=1.6, tileGridSize=(8, 8))
    l_clahe = clahe.apply(l_chan)
    l_balanced = cv2.addWeighted(l_divided, 0.50, l_clahe, 0.50, 0)

    return cv2.cvtColor(cv2.merge((l_balanced, a_chan, b_chan)), cv2.COLOR_LAB2BGR)


def remove_background_hybrid(
    corrected_bgr: np.ndarray,
    sensitivity: float = 24.0,
    prefer_rembg: bool = True,
) -> Tuple[np.ndarray, str]:
    """
    Remove o fundo da folha de papel preservando detalhes internos (como olhos brancos
    ou partes claras contornadas por canetinha/lápis):
    - Se `rembg` estiver instalado no servidor e `prefer_rembg=True`, utiliza `rembg.remove`.
    - Caso contrário, executa o motor OpenCV de 3 estágios:
      1) Detecção de traços/cor + fechamento morfológico de contornos.
      2) FloodFill a partir das 4 margens externas da folha (garante que áreas brancas
         INTERNAS ao contorno do personagem NÃO sejam apagadas!).
      3) Refinamento GrabCut nas bordas de transição quando há margem suficiente.
    """
    if prefer_rembg and is_rembg_available():
        try:
            import rembg  # type: ignore

            rgb = cv2.cvtColor(corrected_bgr, cv2.COLOR_BGR2RGB)
            pil_in = Image.fromarray(rgb)
            buf = io.BytesIO()
            pil_in.save(buf, format="PNG")
            out_bytes = rembg.remove(buf.getvalue())
            rgba_out = np.asarray(Image.open(io.BytesIO(out_bytes)).convert("RGBA"))
            alpha = rgba_out[:, :, 3]
            if np.count_nonzero(alpha > 30) > 150:
                return alpha, "rembg_u2net"
        except Exception:
            pass

    h, w = corrected_bgr.shape[:2]
    # Ignora uma fina borda externa (2%) caso haja sombra da borda da folha/moldura
    border_margin = max(4, min(h, w) // 28)
    strips = [
        corrected_bgr[:border_margin, :, :].reshape(-1, 3),
        corrected_bgr[h - border_margin :, :, :].reshape(-1, 3),
        corrected_bgr[:, :border_margin, :].reshape(-1, 3),
        corrected_bgr[:, w - border_margin :, :].reshape(-1, 3),
    ]
    paper_color_bgr = np.median(np.concatenate(strips, axis=0), axis=0)

    # Diferença cromática perceptual em LAB separando Luminância (sombra) de Croma (cor real de lápis/canetinha)
    paper_patch = np.uint8([[paper_color_bgr]])
    paper_lab = cv2.cvtColor(paper_patch, cv2.COLOR_BGR2LAB)[0, 0].astype(np.float32)
    img_lab = cv2.cvtColor(corrected_bgr, cv2.COLOR_BGR2LAB).astype(np.float32)
    diff_lab = img_lab - paper_lab
    delta_e = np.linalg.norm(diff_lab, axis=2)
    chroma_diff = np.hypot(diff_lab[:, :, 1], diff_lab[:, :, 2])

    gray = cv2.cvtColor(corrected_bgr, cv2.COLOR_BGR2GRAY)
    gray_smooth = cv2.GaussianBlur(gray, (3, 3), 0)
    adaptive_ink = cv2.adaptiveThreshold(
        gray_smooth,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY_INV,
        25,
        10,
    )

    # Aceita cor real (croma distinto do papel) OU escurecimento forte OU traço nítido local (adaptive_ink),
    # ignorando sombras suaves acinzentadas da folha!
    color_or_dark_fill = ((chroma_diff > max(11.0, sensitivity * 0.52)) | (delta_e > sensitivity * 1.45)).astype(
        np.uint8
    ) * 255
    ink_or_color = cv2.bitwise_or(color_or_dark_fill, adaptive_ink)

    # Zera margem externa de 1.5% para eliminar bordas de mesa/sombra periférica da fotografia
    edge_pad = max(4, min(h, w) // 64)
    ink_or_color[:edge_pad, :] = 0
    ink_or_color[h - edge_pad :, :] = 0
    ink_or_color[:, :edge_pad] = 0
    ink_or_color[:, w - edge_pad :] = 0

    # Fecha pequenas falhas no traço de lápis para proteger o interior do personagem
    close_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    barrier = cv2.morphologyEx(ink_or_color, cv2.MORPH_CLOSE, close_kernel, iterations=2)

    # FloodFill do fundo externo a partir das margens: tudo que o FloodFill alcança é papel externo;
    # tudo que está cercado pelo contorno (inclusive rostos/olhos brancos!) permanece protegido!
    inv_paper = cv2.bitwise_not(barrier)
    ff_work = inv_paper.copy()
    ff_mask = np.zeros((h + 2, w + 2), dtype=np.uint8)
    seed_points = [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1), (w // 2, 0), (w // 2, h - 1)]
    for sx, sy in seed_points:
        if ff_work[sy, sx] == 255:
            cv2.floodFill(ff_work, ff_mask, (sx, sy), 128)

    # Pixels marcados com 128 são fundo externo conectado às bordas da folha
    foreground_mask = np.where(ff_work == 128, 0, 255).astype(np.uint8)

    # Remove pequenos ruídos isolados fora do personagem (mantendo traços finos de caneta intactos!)
    open_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    foreground_mask = cv2.morphologyEx(foreground_mask, cv2.MORPH_OPEN, open_kernel, iterations=1)

    # Filtra componentes conexos exigindo presença real de traço nítido ou croma (descarta manchas suaves de sombra)
    strong_signal = cv2.bitwise_or(adaptive_ink, (chroma_diff > 14.0).astype(np.uint8) * 255)
    contours, _ = cv2.findContours(foreground_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    filtered_mask = np.zeros_like(foreground_mask)
    min_area = max(90.0, 0.0008 * float(h * w))
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < min_area:
            continue
        comp_mask = np.zeros_like(foreground_mask)
        cv2.drawContours(comp_mask, [cnt], -1, 255, thickness=cv2.FILLED)
        signal_pixels = int(np.count_nonzero(cv2.bitwise_and(strong_signal, comp_mask)))
        if signal_pixels >= 25:
            filtered_mask = cv2.bitwise_or(filtered_mask, comp_mask)

    # Refinamento opcional com GrabCut na banda de borda do personagem (rápido em CPU)
    fg_ratio = float(np.count_nonzero(filtered_mask)) / float(h * w)
    engine_name = "opencv_floodfill_contour_shield"
    if 0.03 <= fg_ratio <= 0.85 and max(h, w) <= 1200:
        try:
            gc_mask = np.full((h, w), cv2.GC_PR_BGD, dtype=np.uint8)
            sure_bg = cv2.dilate(filtered_mask, close_kernel, iterations=3) == 0
            sure_fg = cv2.erode(filtered_mask, open_kernel, iterations=2) > 0
            prob_fg = filtered_mask > 0

            gc_mask[sure_bg] = cv2.GC_BGD
            gc_mask[prob_fg] = cv2.GC_PR_FGD
            gc_mask[sure_fg] = cv2.GC_FGD

            if np.any(gc_mask == cv2.GC_FGD) and np.any(gc_mask == cv2.GC_BGD):
                bgd_model = np.zeros((1, 65), np.float64)
                fgd_model = np.zeros((1, 65), np.float64)
                cv2.grabCut(corrected_bgr, gc_mask, None, bgd_model, fgd_model, 1, cv2.GC_INIT_WITH_MASK)
                refined = np.where((gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
                # Garante que buracos internos protegidos pelo contorno não sejam reabertos
                refined = cv2.bitwise_or(refined, cv2.erode(filtered_mask, open_kernel, iterations=1))
                if float(np.count_nonzero(refined)) / float(h * w) >= 0.02:
                    filtered_mask = refined
                    engine_name = "opencv_grabcut_contour_shield"
        except Exception:
            pass

    if float(np.count_nonzero(filtered_mask)) / float(h * w) < 0.01:
        filtered_mask[:] = 255

    soft_alpha = cv2.GaussianBlur(filtered_mask, (3, 3), 0)
    return soft_alpha, engine_name


def build_3d_generation_ready_image(corrected_rgb: np.ndarray, alpha_mask: np.ndarray, canvas_size: int = 1024) -> bytes:
    """
    Prepara uma imagem padronizada 1024x1024 otimizada para ferramentas de Image-to-3D
    (Tripo Studio, Meshy, Hunyuan3D):
    - Recorta o bounding box exato do personagem.
    - Centraliza com ocupação de 84% do quadro quadrado (margem limpa de 8% em todos os lados).
    - Aplica fundo neutro claro uniforme (#F8FAFC) com canal alfa limpo no PNG RGBA.
    """
    ys, xs = np.where(alpha_mask > 25)
    h, w = alpha_mask.shape[:2]
    if len(xs) > 0 and len(ys) > 0:
        x0, x1 = int(xs.min()), int(xs.max()) + 1
        y0, y1 = int(ys.min()), int(ys.max()) + 1
    else:
        x0, y0, x1, y1 = 0, 0, w, h

    crop_rgb = corrected_rgb[y0:y1, x0:x1]
    crop_alpha = alpha_mask[y0:y1, x0:x1]
    ch, cw = crop_rgb.shape[:2]

    target_inner = int(canvas_size * 0.84)
    scale = min(target_inner / max(cw, 1), target_inner / max(ch, 1))
    new_w = max(1, int(round(cw * scale)))
    new_h = max(1, int(round(ch * scale)))

    interp = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
    resized_rgb = cv2.resize(crop_rgb, (new_w, new_h), interpolation=interp)
    resized_alpha = cv2.resize(crop_alpha, (new_w, new_h), interpolation=interp)

    canvas_rgba = np.zeros((canvas_size, canvas_size, 4), dtype=np.uint8)
    offset_x = (canvas_size - new_w) // 2
    offset_y = (canvas_size - new_h) // 2

    canvas_rgba[offset_y : offset_y + new_h, offset_x : offset_x + new_w, :3] = resized_rgb
    canvas_rgba[offset_y : offset_y + new_h, offset_x : offset_x + new_w, 3] = resized_alpha

    out_buf = io.BytesIO()
    Image.fromarray(canvas_rgba, mode="RGBA").save(out_buf, format="PNG", optimize=True)
    return out_buf.getvalue()


def preprocess_and_segment_drawing(
    raw_bytes: bytes,
    morphology_profile: str = "humanoid",
    manual_corners_norm: Optional[List[List[float]]] = None,
    custom_parts: Optional[List[Dict[str, Any]]] = None,
    bg_sensitivity: float = 24.0,
) -> Dict[str, Any]:
    """
    Pipeline integrado de Fase 2:
    1. Correção de perspectiva (automática ou assistida por 4 cantos normalizados).
    2. Compensação de sombra/iluminação em papel (envelope morfológico + CLAHE LAB + filtro bilateral).
    3. Remoção de fundo híbrida (rembg quando disponível ou OpenCV FloodFill + escudo de contorno + GrabCut).
    4. Preparação da imagem 1024x1024 pronta para geração Image-to-3D.
    5. Decomposição morfológica em partes articuláveis + extração de recortes RGBA individuais por parte.
    """
    from app.services.segmentation_service import (
        SAM2AssistedAdapter,
        extract_articulated_part_cutouts,
        propose_character_parts,
    )

    pil_img = ImageOps.exif_transpose(Image.open(io.BytesIO(raw_bytes))).convert("RGB")
    rgb = np.asarray(pil_img)
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

    max_dim = max(bgr.shape[:2])
    if max_dim > 1600:
        scale = 1600.0 / max_dim
        bgr = cv2.resize(
            bgr,
            (int(bgr.shape[1] * scale), int(bgr.shape[0] * scale)),
            interpolation=cv2.INTER_AREA,
        )

    warped_bgr, perspective_applied, applied_corners = detect_and_rectify_sheet(
        bgr, manual_corners_norm=manual_corners_norm
    )
    corrected_bgr = enhance_paper_illumination(warped_bgr)
    soft_alpha, bg_engine = remove_background_hybrid(corrected_bgr, sensitivity=bg_sensitivity)

    h, w = corrected_bgr.shape[:2]
    corrected_rgb = cv2.cvtColor(corrected_bgr, cv2.COLOR_BGR2RGB)
    rgba = np.dstack((corrected_rgb, soft_alpha))

    # Artefatos principais
    corrected_pil = Image.fromarray(corrected_rgb)
    corrected_buf = io.BytesIO()
    corrected_pil.save(corrected_buf, format="PNG", optimize=True)

    mask_buf = io.BytesIO()
    Image.fromarray(soft_alpha).save(mask_buf, format="PNG", optimize=True)

    segmented_buf = io.BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(segmented_buf, format="PNG", optimize=True)

    preview_pil = corrected_pil.copy()
    preview_pil.thumbnail((512, 512), Image.Resampling.LANCZOS)
    preview_buf = io.BytesIO()
    preview_pil.save(preview_buf, format="WEBP", quality=85)

    ready_3d_png = build_3d_generation_ready_image(corrected_rgb, soft_alpha, canvas_size=1024)

    # Partes articuláveis (automáticas conforme morfologia ou customizadas no editor assistido)
    initial_parts = custom_parts if custom_parts else propose_character_parts(soft_alpha, morphology_profile)
    articulated_parts, part_binaries = extract_articulated_part_cutouts(
        corrected_rgb, soft_alpha, initial_parts
    )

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

    foreground_ratio = float(np.count_nonzero(soft_alpha > 25)) / float(h * w)
    sam2_status = SAM2AssistedAdapter().get_status()

    segmentation_metadata: Dict[str, Any] = {
        "pipeline_version": "2.0-phase2-articulated",
        "perspective_corrected": perspective_applied,
        "perspective_corners_norm": applied_corners,
        "bg_sensitivity": bg_sensitivity,
        "processed_width": w,
        "processed_height": h,
        "foreground_coverage": round(foreground_ratio, 4),
        "character_bbox_norm": char_bbox,
        "supported_part_taxonomy": SUPPORTED_PART_LABELS,
        "articulated_parts": articulated_parts,
        "background_removal_engine": bg_engine,
        "rembg_installed": is_rembg_available(),
        "sam2_adapter": sam2_status,
    }

    return {
        "corrected_png": corrected_buf.getvalue(),
        "mask_png": mask_buf.getvalue(),
        "segmented_png": segmented_buf.getvalue(),
        "preview_webp": preview_buf.getvalue(),
        "ready_3d_png": ready_3d_png,
        "part_cutouts": part_binaries,
        "metadata": segmentation_metadata,
    }
