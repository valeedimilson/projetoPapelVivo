from __future__ import annotations

import io
import os
from pathlib import Path
import tempfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw


# Configura banco SQLite isolado e storage temporário antes de importar a aplicação
_TMP_DIR = tempfile.mkdtemp(prefix="desenhovivo_test_")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_TMP_DIR, 'test.sqlite3').as_posix()}"
os.environ["LOCAL_STORAGE_PATH"] = str(Path(_TMP_DIR, "storage"))
os.environ["ADMIN_EMAIL"] = "prof.teste@escola.edu.br"
os.environ["ADMIN_PASSWORD"] = "SenhaSegura2026!"
os.environ["CELERY_TASK_ALWAYS_EAGER"] = "true"

from app.main import create_app  # noqa: E402
from app.providers.generation_providers import (  # noqa: E402
    MeshyProvider,
    ProviderNotConfiguredError,
    TripoProvider,
    list_provider_statuses,
)
from app.services.glb_validator import build_textured_card_glb  # noqa: E402
from app.services.storage import reset_storage_cache  # noqa: E402


def _make_drawing_png(width: int = 640, height: int = 800) -> bytes:
    img = Image.new("RGB", (width, height), (250, 249, 245))
    draw = ImageDraw.Draw(img)
    draw.rectangle([180, 160, 460, 560], fill=(59, 130, 246), outline=(15, 23, 42), width=6)
    draw.ellipse([235, 210, 295, 270], fill=(255, 255, 255), outline=(15, 23, 42), width=4)
    draw.ellipse([345, 210, 405, 270], fill=(255, 255, 255), outline=(15, 23, 42), width=4)
    draw.polygon([(260, 420), (380, 420), (320, 500)], fill=(250, 204, 21))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture(scope="module")
def client():
    reset_storage_cache()
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client


def test_healthcheck_and_provider_transparency(client: TestClient):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "healthy"

    statuses = {p.provider_id: p for p in list_provider_statuses()}
    assert statuses["manual_glb"].is_available is True
    assert statuses["tripo"].is_available is False
    assert statuses["meshy"].is_available is False

    with pytest.raises(ProviderNotConfiguredError):
        TripoProvider().request_generation(b"img", "char-1")

    with pytest.raises(ProviderNotConfiguredError):
        MeshyProvider().request_generation(b"img", "char-1")


def test_rejects_too_small_or_invalid_image(client: TestClient):
    tiny_img = Image.new("RGB", (100, 100), (255, 0, 0))
    buf = io.BytesIO()
    tiny_img.save(buf, format="PNG")

    res = client.post(
        "/api/drawings",
        data={"title": "Pequeno", "morphology_profile": "humanoid"},
        files={"file": ("tiny.png", buf.getvalue(), "image/png")},
    )
    assert res.status_code == 422
    assert "Resolução muito baixa" in res.json()["detail"]


def test_full_end_to_end_mvp_pipeline(client: TestClient):
    # 1. Aluno envia desenho feito à mão
    png_bytes = _make_drawing_png()
    upload_res = client.post(
        "/api/drawings",
        data={
            "title": "Monstro Amigo",
            "character_name": "Monstro Azul",
            "author_nickname": "Ana - 4º Ano",
            "morphology_profile": "humanoid",
        },
        files={"file": ("monstro.png", png_bytes, "image/png")},
    )
    assert upload_res.status_code == 201, upload_res.text
    payload = upload_res.json()
    drawing_id = payload["drawing"]["id"]
    character_id = payload["character_id"]
    job_id = payload["job_id"]

    # 2. Verifica processamento real OpenCV + segmentação -> WAITING_FOR_MODEL
    job_res = client.get(f"/api/jobs/{job_id}")
    assert job_res.status_code == 200
    assert job_res.json()["state"] == "WAITING_FOR_MODEL"

    drawing_res = client.get(f"/api/drawings/{drawing_id}")
    assert drawing_res.status_code == 200
    drawing_data = drawing_res.json()
    assert drawing_data["segmented_url"] is not None

    # 3. Verifica URL temporária assinada (acesso autorizado vs assinatura adulterada bloqueada)
    signed_url = drawing_data["original_url"]
    file_ok = client.get(signed_url)
    assert file_ok.status_code == 200
    assert file_ok.headers["content-type"] == "image/png"

    tampered_url = signed_url.replace("/api/files/", "/api/files/invalido")
    file_denied = client.get(tampered_url)
    assert file_denied.status_code == 403

    # 4. Reutilização de desenho já enviado (Etapa 1) com morfologia 'floating'
    reuse_res = client.post(
        "/api/drawings",
        data={
            "title": "Fantasma Flutuante",
            "character_name": "Fantasma Flutuante",
            "morphology_profile": "floating",
            "reuse_drawing_id": drawing_id,
        },
    )
    assert reuse_res.status_code == 201
    floating_char_id = reuse_res.json()["character_id"]
    floating_anims = client.get(f"/api/characters/{floating_char_id}/animations").json()
    floating_codes = {a["code"] for a in floating_anims}
    assert "idle" in floating_codes
    assert "jump_out" in floating_codes
    assert "walk" not in floating_codes  # 'floating' não exibe caminhada bípede incompatível

    # 5. Proteção de endpoint administrativo sem JWT -> 401
    glb_bytes = build_textured_card_glb(png_bytes, character_name="Monstro Azul")
    unauth_import = client.post(
        f"/api/characters/{character_id}/model",
        files={"file": ("monstro.glb", glb_bytes, "model/gltf-binary")},
    )
    assert unauth_import.status_code == 401

    # 6. Login administrativo e rejeição de arquivo GLB inválido
    login_res = client.post(
        "/api/auth/login",
        json={"email": "prof.teste@escola.edu.br", "password": "SenhaSegura2026!"},
    )
    assert login_res.status_code == 200
    token = login_res.json()["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    bad_glb_res = client.post(
        f"/api/characters/{character_id}/model",
        headers=auth_headers,
        files={"file": ("falso.glb", b"nao-eh-um-glb-binario", "application/octet-stream")},
    )
    assert bad_glb_res.status_code == 422

    # 7. Importação manual de modelo GLB válido
    good_glb_res = client.post(
        f"/api/characters/{character_id}/model",
        headers=auth_headers,
        files={"file": ("monstro.glb", glb_bytes, "model/gltf-binary")},
    )
    assert good_glb_res.status_code == 200, good_glb_res.text
    char_after_glb = good_glb_res.json()
    assert char_after_glb["active_model"] is not None
    assert char_after_glb["active_model"]["is_valid"] is True
    assert char_after_glb["active_model"]["validation_report"]["has_mesh"] is True
    assert char_after_glb["active_model"]["validation_report"]["vertex_count"] == 20
    assert char_after_glb["status"] == "GENERATING_TARGET"

    # 8. Upload/registro do arquivo de reconhecimento MindAR (.mind) -> promove para READY
    synthetic_mind_binary = b"MINDAR_TARGET_BINARY_PAYLOAD_" + (b"\x01\x02\x03\x04" * 32)
    mind_res = client.post(
        f"/api/characters/{character_id}/ar-target",
        files={"file": (f"{character_id}.mind", synthetic_mind_binary, "application/octet-stream")},
    )
    assert mind_res.status_code == 200
    ar_data = mind_res.json()
    assert ar_data["has_target_file"] is True
    assert ar_data["mindar_target_url"] is not None
    assert ar_data["glb_url"] is not None

    # 9. Confirma estado final READY na tarefa e no personagem + auditoria registrada
    final_char = client.get(f"/api/characters/{character_id}").json()
    assert final_char["status"] == "READY"

    final_job = client.get(f"/api/jobs/{job_id}").json()
    assert final_job["state"] == "READY"

    summary = client.get("/api/admin/summary", headers=auth_headers).json()
    assert summary["ready_characters_count"] >= 1
    assert summary["total_api_cost_usd"] == 0.0

    logs = client.get("/api/admin/audit-logs", headers=auth_headers).json()
    logged_actions = {entry["action"] for entry in logs}
    assert "admin_login" in logged_actions
    assert "import_glb_model" in logged_actions


def test_seed_demo_projects_fallback_and_persistence_across_restart(client: TestClient):
    login_res = client.post(
        "/api/auth/login",
        json={"email": "prof.teste@escola.edu.br", "password": "SenhaSegura2026!"},
    )
    token = login_res.json()["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    # Criação de projeto escolar com retenção customizada
    proj_res = client.post(
        "/api/admin/projects",
        headers=auth_headers,
        json={"name": "Oficina 3º Ano", "school_class": "3º B", "retention_days": 60},
    )
    assert proj_res.status_code == 201
    assert proj_res.json()["retention_days"] == 60

    # Geração de personagem demonstrativo completo (folha imprimível + GLB híbrido)
    demo_res = client.post("/api/admin/seed-demo", headers=auth_headers)
    assert demo_res.status_code == 201, demo_res.text
    demo_char = demo_res.json()
    demo_char_id = demo_char["id"]
    assert demo_char["active_model"]["is_valid"] is True

    # Alternância para modo Fallback 2.5D e toggle de animação individual
    patch_res = client.patch(
        f"/api/characters/{demo_char_id}",
        headers=auth_headers,
        json={"render_mode": "2.5d_fallback", "morphology_profile": "winged"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["render_mode"] == "2.5d_fallback"
    assert patch_res.json()["morphology_profile"] == "winged"

    anims = patch_res.json()["animations"]
    wave_anim = next(a for a in anims if a["code"] == "wave")
    toggle_res = client.patch(
        f"/api/characters/{demo_char_id}/animations/{wave_anim['id']}",
        headers=auth_headers,
        json={"is_enabled": False},
    )
    assert toggle_res.status_code == 200
    assert toggle_res.json()["is_enabled"] is False

    # Limpeza de retenção
    cleanup_res = client.post("/api/admin/retention/cleanup", headers=auth_headers)
    assert cleanup_res.status_code == 200
    assert "removed_drawings" in cleanup_res.json()

    # Simula reinicialização da aplicação (novo instância FastAPI lendo o mesmo banco e storage)
    restarted_app = create_app()
    with TestClient(restarted_app) as restarted_client:
        persisted = restarted_client.get(f"/api/characters/{demo_char_id}")
        assert persisted.status_code == 200
        assert persisted.json()["name"] == "Robô Guardião do Papel"
        assert persisted.json()["active_model"]["is_valid"] is True

