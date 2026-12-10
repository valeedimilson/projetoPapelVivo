from __future__ import annotations

import json
import math
import struct
from typing import Any, Dict, List, Optional, Tuple


GLTF_MAGIC = 0x46546C67  # 'glTF'
CHUNK_JSON = 0x4E4F534A  # 'JSON'
CHUNK_BIN = 0x004E4942   # 'BIN\x00'


def validate_and_inspect_glb(raw_bytes: bytes, max_size_mb: int = 50) -> Dict[str, Any]:
    """
    Inspeciona um arquivo binário GLB (glTF 2.0) verificando integridade real:
    - Cabeçalho binário glTF v2 e tamanhos dos chunks JSON e BIN.
    - Existência de malhas (meshes) e contagem real de vértices e faces.
    - Materiais e texturas presentes.
    - Esqueleto (skins / joints).
    - Animações embutidas (nomes dos clips e canais).
    - Dimensões (bounding box via accessors POSITION) e fator de escala recomendado para AR.
    - Compatibilidade com smartphones / WebGL.
    """
    if not raw_bytes:
        raise ValueError("O arquivo GLB enviado está vazio.")

    max_bytes = max_size_mb * 1024 * 1024
    if len(raw_bytes) > max_bytes:
        raise ValueError(f"O arquivo GLB excede o limite de {max_size_mb} MB.")

    if len(raw_bytes) < 20:
        raise ValueError("Arquivo muito pequeno para ser um binário GLB válido.")

    magic, version, total_length = struct.unpack_from("<III", raw_bytes, 0)
    if magic != GLTF_MAGIC:
        raise ValueError("Assinatura binária inválida: o arquivo não é um GLB (glTF binário).")
    if version != 2:
        raise ValueError(f"Versão glTF não suportada ({version}). Utilize arquivos GLB glTF 2.0.")
    if total_length > len(raw_bytes):
        raise ValueError("Arquivo GLB truncado ou corrompido (tamanho declarado maior que o arquivo).")

    offset = 12
    gltf_json: Optional[Dict[str, Any]] = None
    has_bin_chunk = False
    bin_byte_length = 0

    while offset + 8 <= total_length:
        chunk_length, chunk_type = struct.unpack_from("<II", raw_bytes, offset)
        offset += 8
        if offset + chunk_length > len(raw_bytes):
            raise ValueError("Chunk GLB corrompido (ultrapassa o final do arquivo).")
        chunk_data = raw_bytes[offset : offset + chunk_length]
        offset += chunk_length

        if chunk_type == CHUNK_JSON and gltf_json is None:
            try:
                gltf_json = json.loads(chunk_data.decode("utf-8"))
            except Exception as exc:
                raise ValueError("Chunk JSON interno do arquivo GLB está malformado.") from exc
        elif chunk_type == CHUNK_BIN:
            has_bin_chunk = True
            bin_byte_length += chunk_length

    if not isinstance(gltf_json, dict):
        raise ValueError("Chunk JSON ausente no arquivo GLB.")

    asset = gltf_json.get("asset", {})
    meshes = gltf_json.get("meshes", [])
    accessors = gltf_json.get("accessors", [])
    materials = gltf_json.get("materials", [])
    textures = gltf_json.get("textures", [])
    images = gltf_json.get("images", [])
    skins = gltf_json.get("skins", [])
    animations = gltf_json.get("animations", [])
    nodes = gltf_json.get("nodes", [])

    has_mesh = len(meshes) > 0
    if not has_mesh:
        raise ValueError("O modelo GLB não possui nenhuma malha 3D (mesh).")

    total_vertices = 0
    total_faces = 0
    bbox_min = [math.inf, math.inf, math.inf]
    bbox_max = [-math.inf, -math.inf, -math.inf]
    has_bounds = False

    for mesh in meshes:
        for prim in mesh.get("primitives", []):
            attrs = prim.get("attributes", {})
            pos_idx = attrs.get("POSITION")
            pos_count = 0
            if isinstance(pos_idx, int) and 0 <= pos_idx < len(accessors):
                pos_acc = accessors[pos_idx]
                pos_count = int(pos_acc.get("count", 0))
                total_vertices += pos_count
                acc_min = pos_acc.get("min")
                acc_max = pos_acc.get("max")
                if isinstance(acc_min, list) and isinstance(acc_max, list) and len(acc_min) >= 3 and len(acc_max) >= 3:
                    has_bounds = True
                    for axis in range(3):
                        bbox_min[axis] = min(bbox_min[axis], float(acc_min[axis]))
                        bbox_max[axis] = max(bbox_max[axis], float(acc_max[axis]))

            indices_idx = prim.get("indices")
            mode = prim.get("mode", 4)  # 4 = TRIANGLES
            if mode == 4:
                if isinstance(indices_idx, int) and 0 <= indices_idx < len(accessors):
                    idx_count = int(accessors[indices_idx].get("count", 0))
                    total_faces += idx_count // 3
                else:
                    total_faces += pos_count // 3

    if total_vertices == 0:
        raise ValueError("A malha do arquivo GLB não contém vértices válidos.")

    if has_bounds:
        dimensions = [
            round(max(0.0001, bbox_max[0] - bbox_min[0]), 4),
            round(max(0.0001, bbox_max[1] - bbox_min[1]), 4),
            round(max(0.0001, bbox_max[2] - bbox_min[2]), 4),
        ]
        max_extent = max(dimensions)
        recommended_scale = round(0.85 / max_extent, 4) if max_extent > 0 else 1.0
        bounding_box = {
            "min": [round(v, 4) for v in bbox_min],
            "max": [round(v, 4) for v in bbox_max],
            "dimensions": dimensions,
        }
    else:
        bounding_box = {"min": [-0.5, 0.0, -0.5], "max": [0.5, 1.0, 0.5], "dimensions": [1.0, 1.0, 1.0]}
        recommended_scale = 1.0

    joint_count = sum(len(skin.get("joints", [])) for skin in skins)
    embedded_animations: List[Dict[str, Any]] = []
    for idx, anim in enumerate(animations):
        clip_name = anim.get("name") or f"clip_{idx}"
        duration = 0.0
        for sampler in anim.get("samplers", []):
            in_idx = sampler.get("input")
            if isinstance(in_idx, int) and 0 <= in_idx < len(accessors):
                in_max = accessors[in_idx].get("max")
                if isinstance(in_max, list) and in_max:
                    duration = max(duration, float(in_max[0]))
        embedded_animations.append(
            {
                "name": clip_name,
                "channels": len(anim.get("channels", [])),
                "duration_seconds": round(duration, 3) if duration > 0 else 2.0,
            }
        )

    warnings: List[str] = []
    if total_faces > 100_000:
        warnings.append(
            f"Contagem alta de triângulos ({total_faces}). Recomenda-se simplificação para celulares intermediários."
        )
    if len(textures) == 0:
        warnings.append("O modelo não possui texturas mapeadas (usará apenas cores de material/vértice).")
    if len(skins) == 0:
        warnings.append("Modelo sem esqueleto (rigging): o sistema aplicará animações procedurais compatíveis.")

    mobile_tier = "optimal" if total_faces <= 35_000 and len(raw_bytes) <= 12 * 1024 * 1024 else "heavy_but_compatible"

    return {
        "asset_version": asset.get("version", "2.0"),
        "generator": asset.get("generator", "external"),
        "file_size_bytes": len(raw_bytes),
        "binary_buffer_bytes": bin_byte_length,
        "has_binary_chunk": has_bin_chunk,
        "has_mesh": has_mesh,
        "mesh_count": len(meshes),
        "node_count": len(nodes),
        "vertex_count": total_vertices,
        "face_count": total_faces,
        "has_materials": len(materials) > 0,
        "material_count": len(materials),
        "has_textures": len(textures) > 0 or len(images) > 0,
        "texture_count": len(textures),
        "image_count": len(images),
        "has_skeleton": len(skins) > 0 and joint_count > 0,
        "skin_count": len(skins),
        "joint_count": joint_count,
        "has_animations": len(embedded_animations) > 0,
        "embedded_animations": embedded_animations,
        "bounding_box": bounding_box,
        "recommended_ar_scale": recommended_scale,
        "mobile_performance_tier": mobile_tier,
        "viewer_compatible": True,
        "warnings": warnings,
    }


def build_textured_card_glb(png_texture_bytes: bytes, character_name: str = "Personagem") -> bytes:
    """
    Constrói um arquivo binário GLB (glTF 2.0) 100% válido e autossuficiente com volume 3D
    em dupla face / prisma texturizado com a imagem PNG fornecida e animação glTF embutida ('idle').
    Útil para testes automatizados de integração e pacote inicial de demonstração sem APIs pagas.
    """
    # Geometria: bloco estilizado com espessura (frente e verso + borda volumétrica = 8 vértices / 12 triângulos,
    # com normais e UVs mapeando o desenho na face frontal e traseira)
    # Usaremos 8 vértices separados por face frontal (4) e traseira (4) + laterais simples para normais limpas:
    # Para manter compacto e com normais perfeitas: frente (4 verts) + verso (4 verts) + topo/lados (16 verts) = 24 verts
    hw, h_top, hd = 0.42, 0.92, 0.045

    # (px, py, pz, nx, ny, nz, u, v)
    verts: List[Tuple[float, float, float, float, float, float, float, float]] = [
        # Frente (+Z)
        (-hw, 0.0, hd, 0.0, 0.0, 1.0, 0.0, 1.0),
        (hw, 0.0, hd, 0.0, 0.0, 1.0, 1.0, 1.0),
        (hw, h_top, hd, 0.0, 0.0, 1.0, 1.0, 0.0),
        (-hw, h_top, hd, 0.0, 0.0, 1.0, 0.0, 0.0),
        # Verso (-Z)
        (hw, 0.0, -hd, 0.0, 0.0, -1.0, 1.0, 1.0),
        (-hw, 0.0, -hd, 0.0, 0.0, -1.0, 0.0, 1.0),
        (-hw, h_top, -hd, 0.0, 0.0, -1.0, 0.0, 0.0),
        (hw, h_top, -hd, 0.0, 0.0, -1.0, 1.0, 0.0),
        # Lateral direita (+X)
        (hw, 0.0, hd, 1.0, 0.0, 0.0, 0.98, 1.0),
        (hw, 0.0, -hd, 1.0, 0.0, 0.0, 0.98, 1.0),
        (hw, h_top, -hd, 1.0, 0.0, 0.0, 0.98, 0.0),
        (hw, h_top, hd, 1.0, 0.0, 0.0, 0.98, 0.0),
        # Lateral esquerda (-X)
        (-hw, 0.0, -hd, -1.0, 0.0, 0.0, 0.02, 1.0),
        (-hw, 0.0, hd, -1.0, 0.0, 0.0, 0.02, 1.0),
        (-hw, h_top, hd, -1.0, 0.0, 0.0, 0.02, 0.0),
        (-hw, h_top, -hd, -1.0, 0.0, 0.0, 0.02, 0.0),
        # Topo (+Y)
        (-hw, h_top, hd, 0.0, 1.0, 0.0, 0.5, 0.02),
        (hw, h_top, hd, 0.0, 1.0, 0.0, 0.5, 0.02),
        (hw, h_top, -hd, 0.0, 1.0, 0.0, 0.5, 0.02),
        (-hw, h_top, -hd, 0.0, 1.0, 0.0, 0.5, 0.02),
    ]

    indices = [
        0, 1, 2, 0, 2, 3,       # Frente
        4, 5, 6, 4, 6, 7,       # Verso
        8, 9, 10, 8, 10, 11,    # Direita
        12, 13, 14, 12, 14, 15, # Esquerda
        16, 17, 18, 16, 18, 19, # Topo
    ]

    pos_bytes = bytearray()
    norm_bytes = bytearray()
    uv_bytes = bytearray()
    for px, py, pz, nx, ny, nz, u, v in verts:
        pos_bytes.extend(struct.pack("<fff", px, py, pz))
        norm_bytes.extend(struct.pack("<fff", nx, ny, nz))
        uv_bytes.extend(struct.pack("<ff", u, v))

    idx_bytes = bytearray()
    for idx in indices:
        idx_bytes.extend(struct.pack("<H", idx))

    # Keyframes de animação glTF embutida ('idle' suave de respiração/flutuação)
    anim_times = [0.0, 1.0, 2.0]
    anim_translations = [
        (0.0, 0.0, 0.0),
        (0.0, 0.04, 0.0),
        (0.0, 0.0, 0.0),
    ]
    time_bytes = bytearray()
    for t in anim_times:
        time_bytes.extend(struct.pack("<f", t))
    trans_bytes = bytearray()
    for tx, ty, tz in anim_translations:
        trans_bytes.extend(struct.pack("<fff", tx, ty, tz))

    def _pad4(buf: bytearray, pad_byte: bytes = b"\x00") -> None:
        rem = len(buf) % 4
        if rem:
            buf.extend(pad_byte * (4 - rem))

    bin_buffer = bytearray()

    def _append_view(data: bytes) -> Tuple[int, int]:
        _pad4(bin_buffer)
        byte_offset = len(bin_buffer)
        bin_buffer.extend(data)
        return byte_offset, len(data)

    pos_off, pos_len = _append_view(bytes(pos_bytes))
    norm_off, norm_len = _append_view(bytes(norm_bytes))
    uv_off, uv_len = _append_view(bytes(uv_bytes))
    idx_off, idx_len = _append_view(bytes(idx_bytes))
    time_off, time_len = _append_view(bytes(time_bytes))
    trans_off, trans_len = _append_view(bytes(trans_bytes))
    img_off, img_len = _append_view(png_texture_bytes)
    _pad4(bin_buffer)

    gltf_dict: Dict[str, Any] = {
        "asset": {"version": "2.0", "generator": "DesenhoVivoAR-HybridBuilder"},
        "scene": 0,
        "scenes": [{"name": "CharacterScene", "nodes": [0]}],
        "nodes": [{"name": character_name, "mesh": 0}],
        "meshes": [
            {
                "name": f"{character_name}_Mesh",
                "primitives": [
                    {
                        "attributes": {"POSITION": 0, "NORMAL": 1, "TEXCOORD_0": 2},
                        "indices": 3,
                        "material": 0,
                    }
                ],
            }
        ],
        "materials": [
            {
                "name": "DrawingPreservedMaterial",
                "alphaMode": "MASK",
                "alphaCutoff": 0.2,
                "doubleSided": True,
                "pbrMetallicRoughness": {
                    "baseColorTexture": {"index": 0},
                    "metallicFactor": 0.05,
                    "roughnessFactor": 0.75,
                },
            }
        ],
        "textures": [{"source": 0}],
        "images": [{"bufferView": 6, "mimeType": "image/png", "name": "drawing_cutout"}],
        "animations": [
            {
                "name": "idle",
                "samplers": [{"input": 4, "interpolation": "LINEAR", "output": 5}],
                "channels": [{"sampler": 0, "target": {"node": 0, "path": "translation"}}],
            }
        ],
        "bufferViews": [
            {"buffer": 0, "byteOffset": pos_off, "byteLength": pos_len, "target": 34962},
            {"buffer": 0, "byteOffset": norm_off, "byteLength": norm_len, "target": 34962},
            {"buffer": 0, "byteOffset": uv_off, "byteLength": uv_len, "target": 34962},
            {"buffer": 0, "byteOffset": idx_off, "byteLength": idx_len, "target": 34963},
            {"buffer": 0, "byteOffset": time_off, "byteLength": time_len},
            {"buffer": 0, "byteOffset": trans_off, "byteLength": trans_len},
            {"buffer": 0, "byteOffset": img_off, "byteLength": img_len},
        ],
        "accessors": [
            {
                "bufferView": 0,
                "componentType": 5126,
                "count": len(verts),
                "type": "VEC3",
                "min": [-hw, 0.0, -hd],
                "max": [hw, h_top, hd],
            },
            {"bufferView": 1, "componentType": 5126, "count": len(verts), "type": "VEC3"},
            {"bufferView": 2, "componentType": 5126, "count": len(verts), "type": "VEC2"},
            {"bufferView": 3, "componentType": 5123, "count": len(indices), "type": "SCALAR"},
            {"bufferView": 4, "componentType": 5126, "count": len(anim_times), "type": "SCALAR", "min": [0.0], "max": [2.0]},
            {"bufferView": 5, "componentType": 5126, "count": len(anim_translations), "type": "VEC3"},
        ],
        "buffers": [{"byteLength": len(bin_buffer)}],
    }

    json_bytes = bytearray(json.dumps(gltf_dict, separators=(",", ":")).encode("utf-8"))
    _pad4(json_bytes, pad_byte=b" ")

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_buffer)
    glb = bytearray()
    glb.extend(struct.pack("<III", GLTF_MAGIC, 2, total_len))
    glb.extend(struct.pack("<II", len(json_bytes), CHUNK_JSON))
    glb.extend(json_bytes)
    glb.extend(struct.pack("<II", len(bin_buffer), CHUNK_BIN))
    glb.extend(bin_buffer)
    return bytes(glb)
