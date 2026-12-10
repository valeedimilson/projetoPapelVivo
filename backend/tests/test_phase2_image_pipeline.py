from __future__ import annotations

import io
import json
import struct
from typing import Tuple

from fastapi.testclient import TestClient
import numpy as np
from PIL import Image, ImageDraw
import pytest

from app.main import create_app
from app.services.glb_validator import CHUNK_BIN, CHUNK_JSON, GLTF_MAGIC
from app.services.image_pipeline import preprocess_and_segment_drawing
from app.services.storage import reset_storage_cache


def _make_tilted_sheet_with_white_eyes() -> Tuple[bytes, Tuple[int, int]]:
    """
    Cria uma fotografia realista de carteira escolar escura contendo uma folha branca
    inclinada em perspectiva e um personagem desenhado com olhos brancos internos
    cercados por contorno escuro (teste crítico para não furar os olhos na remoção de fundo!).
    """
    img = Image.new("RGB", (800, 900), (42, 38, 35))  # Mesa escura
    draw = ImageDraw.Draw(img)

    # Folha clara levemente inclinada em perspectiva sobre a mesa
    sheet_poly = [(110, 85), (695, 65), (725, 825), (85, 840)]
    draw.polygon(sheet_poly, fill=(248, 246, 240))

    # Personagem estilo polvo/criatura com contorno fechado e olhos brancos não pintados
    draw.ellipse([260, 200, 540, 480], fill=(16, 185, 129), outline=(15, 23, 42), width=10)
    # Olho esquerdo branco interno cercado por linha escura
    draw.ellipse([315, 285, 385, 355], fill=(248, 246, 240), outline=(15, 23, 42), width=8)
    # Olho direito branco interno cercado por linha escura
    draw.ellipse([415, 285, 485, 355], fill=(248, 246, 240), outline=(15, 23, 42), width=8)

    # Tentáculos inferiores
    for tx in (280, 355, 435, 510):
        draw.line([(tx, 465), (tx - 20, 700)], fill=(16, 185, 129), width=34)
        draw.line([(tx, 465), (tx - 20, 700)], fill=(15, 23, 42), width=6)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue(), (350, 320)


def _build_untextured_distorted_glb() -> bytes:
    """
    Constrói um arquivo GLB válido porém SEM texturas e com proporção muito larga (3.5 : 0.4),
    simulando um modelo 3D externo que descaracterizou o desenho original do aluno.
    """
    verts = [
        (-1.75, 0.0, 0.0),
        (1.75, 0.0, 0.0),
        (0.0, 0.4, 0.0),
    ]
    pos_bytes = bytearray()
    for x, y, z in verts:
        pos_bytes.extend(struct.pack("<fff", x, y, z))
    while len(pos_bytes) % 4 != 0:
        pos_bytes.append(0)

    gltf = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 36}],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": 3,
                "type": "VEC3",
                "min": [-1.75, 0.0, 0.0],
                "max": [1.75, 0.4, 0.0],
            }
        ],
        "buffers": [{"byteLength": len(pos_bytes)}],
    }
    jb = bytearray(json.dumps(gltf, separators=(",", ":")).encode("utf-8"))
    while len(jb) % 4 != 0:
        jb.extend(b" ")

    total = 12 + 8 + len(jb) + 8 + len(pos_bytes)
    out = bytearray()
    out.extend(struct.pack("<III", GLTF_MAGIC, 2, total))
    out.extend(struct.pack("<II", len(jb), CHUNK_JSON))
    out.extend(jb)
    out.extend(struct.pack("<II", len(pos_bytes), CHUNK_BIN))
    out.extend(pos_bytes)
    return bytes(out)


@pytest.fixture(scope="module")
def phase2_client():
    reset_storage_cache()
    app = create_app()
    with TestClient(app) as c:
        yield c


def test_perspective_detection_and_white_eye_preservation():
    png_bytes, _ = _make_tilted_sheet_with_white_eyes()
    res = preprocess_and_segment_drawing(png_bytes, morphology_profile="tentacle")

    # 1. Detectou automaticamente as 4 bordas da folha inclinada sobre a mesa escura!
    assert res["metadata"]["perspective_corrected"] is True

    # 2. Folha padronizada 1024x1024 RGBA gerada para Image-to-3D
    ready_img = Image.open(io.BytesIO(res["ready_3d_png"]))
    assert ready_img.size == (1024, 1024)
    assert ready_img.mode == "RGBA"

    # 3. Fundo externo nas bordas ficou transparente, enquanto o interior do personagem permaneceu opaco
    seg_rgba = np.asarray(Image.open(io.BytesIO(res["segmented_png"])).convert("RGBA"))
    assert int(seg_rgba[5, 5, 3]) < 15  # Canto externo da folha = transparente
    # Centro da cabeça/olhos dentro do contorno fechado permanece opaco (não perfurado!)
    h, w = seg_rgba.shape[:2]
    center_patch_alpha = seg_rgba[int(h * 0.28) : int(h * 0.34), int(w * 0.36) : int(w * 0.44), 3]
    assert float(center_patch_alpha.mean()) > 220.0

    # 4. Decomposição não-humana ('tentacle') gerou partes de tentáculos e corpo
    labels = {p["semantic_label"] for p in res["metadata"]["articulated_parts"]}
    assert "body" in labels
    assert "tentacles" in labels
    assert len(res["part_cutouts"]) >= 3


def test_assisted_reprocess_and_visual_preservation_25d_fallback(phase2_client: TestClient):
    png_bytes, _ = _make_tilted_sheet_with_white_eyes()

    upload_res = phase2_client.post(
        "/api/drawings",
        data={
            "title": "Polvo Estelar",
            "character_name": "Polvo Estelar",
            "morphology_profile": "tentacle",
        },
        files={"file": ("polvo.png", png_bytes, "image/png")},
    )
    assert upload_res.status_code == 201
    drawing_id = upload_res.json()["drawing"]["id"]
    char_id = upload_res.json()["character_id"]

    # Verifica presença de ready_for_3d_url e recortes de partes assinados
    drawing_data = upload_res.json()["drawing"]
    assert drawing_data["ready_for_3d_url"] is not None
    assert len(drawing_data["articulated_parts"]) >= 3

    first_part_url = drawing_data["articulated_parts"][0]["cutout_url"]
    assert first_part_url is not None
    part_resp = phase2_client.get(first_part_url)
    assert part_resp.status_code == 200
    assert part_resp.headers["content-type"] == "image/png"

    # Reprocessamento assistido: altera cantos manuais, morfologia 'winged' e partes customizadas
    reproc_res = phase2_client.post(
        f"/api/drawings/{drawing_id}/reprocess",
        json={
            "perspective_corners_norm": [[0.12, 0.08], [0.88, 0.07], [0.90, 0.92], [0.10, 0.93]],
            "bg_sensitivity": 26.0,
            "morphology_profile": "winged",
            "articulated_parts": [
                {
                    "part_id": "body",
                    "semantic_label": "body",
                    "display_name": "Corpo",
                    "bbox_norm": [0.25, 0.25, 0.50, 0.55],
                    "pivot_norm": [0.50, 0.50],
                    "z_layer": 0,
                },
                {
                    "part_id": "wing_l",
                    "semantic_label": "wings",
                    "display_name": "Asa Esquerda",
                    "side": "left",
                    "bbox_norm": [0.05, 0.15, 0.35, 0.55],
                    "pivot_norm": [0.35, 0.42],
                    "z_layer": -1,
                },
                {
                    "part_id": "eyes_1",
                    "semantic_label": "eyes",
                    "display_name": "Olhos",
                    "bbox_norm": [0.30, 0.20, 0.40, 0.22],
                    "pivot_norm": [0.50, 0.30],
                    "z_layer": 3,
                },
            ],
        },
    )
    assert reproc_res.status_code == 200, reproc_res.text
    updated_parts = reproc_res.json()["articulated_parts"]
    updated_labels = {p["semantic_label"] for p in updated_parts}
    assert "wings" in updated_labels
    assert "body" in updated_labels

    # Verifica que o endpoint AR-Target entrega as partes articuladas para o MindAR!
    ar_target = phase2_client.get(f"/api/characters/{char_id}/ar-target").json()
    assert len(ar_target["articulated_parts"]) >= 2

    # Importa um GLB descaracterizado (sem texturas e proporção distorcida) -> avaliador deve recomendar Fallback 2.5D!
    login_res = phase2_client.post(
        "/api/auth/login",
        json={"email": "prof.teste@escola.edu.br", "password": "SenhaSegura2026!"},
    )
    token = login_res.json()["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    distorted_glb = _build_untextured_distorted_glb()
    import_res = phase2_client.post(
        f"/api/characters/{char_id}/model",
        headers=auth_headers,
        files={"file": ("generico_sem_textura.glb", distorted_glb, "model/gltf-binary")},
    )
    assert import_res.status_code == 200
    vp_report = import_res.json()["active_model"]["validation_report"]["visual_preservation"]
    assert vp_report["has_preserved_textures"] is False
    assert vp_report["recommend_2_5d_fallback"] is True

    # Aciona o mecanismo de Fallback 2.5D Articulado com 1 clique
    fb_res = phase2_client.post(f"/api/characters/{char_id}/activate-25d-fallback")
    assert fb_res.status_code == 200
    assert fb_res.json()["render_mode"] == "2.5d_fallback"
    assert fb_res.json()["visual_preservation_score"] == 1.0


def test_stick_figure_kept_while_soft_paper_shadow_rejected():
    """
    Reproduz o cenário real de foto de celular: boneco palito de cabeça triangular
    desenhado a caneta preta em papel levemente amassado com sombra suave no topo.
    """
    import cv2

    canvas = np.full((700, 600, 3), (225, 220, 210), dtype=np.uint8)

    # Mancha suave de sombra cinza no topo da folha (sem traço nítido nem cor saturada)
    shadow_patch = np.zeros((700, 600), dtype=np.float32)
    cv2.circle(shadow_patch, (280, 75), 45, 34.0, -1)
    shadow_patch = cv2.GaussianBlur(shadow_patch, (61, 61), 22)
    for c in range(3):
        canvas[:, :, c] = np.clip(canvas[:, :, c].astype(np.float32) - shadow_patch, 0, 255).astype(np.uint8)

    # Boneco palito de cabeça triangular no centro (caneta escura)
    pts = np.array([[300, 220], [220, 360], [380, 360]], dtype=np.int32)
    cv2.polylines(canvas, [pts], isClosed=True, color=(20, 20, 20), thickness=5)
    cv2.circle(canvas, (275, 305), 8, (20, 20, 20), 3)
    cv2.circle(canvas, (325, 305), 8, (20, 20, 20), 3)
    cv2.line(canvas, (300, 360), (300, 520), (20, 20, 20), 5)
    cv2.line(canvas, (240, 420), (360, 420), (20, 20, 20), 5)
    cv2.line(canvas, (300, 520), (245, 615), (20, 20, 20), 5)
    cv2.line(canvas, (300, 520), (355, 615), (20, 20, 20), 5)

    buf = io.BytesIO()
    Image.fromarray(canvas).save(buf, format="PNG")

    res = preprocess_and_segment_drawing(buf.getvalue(), morphology_profile="2.5d_puppet")
    seg_rgba = np.asarray(Image.open(io.BytesIO(res["segmented_png"])).convert("RGBA"))

    # A sombra suave no topo (y=75, x=280) deve ter sido descartada (alfa ~ 0)
    assert int(seg_rgba[75, 280, 3]) < 15
    # O interior da cabeça triangular (y=320, x=300) e as pernas finas devem estar preservados!
    assert int(seg_rgba[320, 300, 3]) > 220
    assert int(seg_rgba[420, 300, 3]) > 200

