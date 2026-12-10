from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.models.entities import AnimationCode, MorphologyProfile


ANIMATION_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "code": AnimationCode.IDLE.value,
        "label": "Espera (Respirando)",
        "duration_seconds": 3.0,
        "synonyms": ["idle", "stand", "breathe", "wait", "rest"],
        "compatible_morphologies": [
            MorphologyProfile.HUMANOID.value,
            MorphologyProfile.QUADRUPED.value,
            MorphologyProfile.WINGED.value,
            MorphologyProfile.TENTACLE.value,
            MorphologyProfile.FLOATING.value,
            MorphologyProfile.PUPPET_2_5D.value,
        ],
    },
    {
        "code": AnimationCode.JUMP_OUT.value,
        "label": "Saltar para fora do papel",
        "duration_seconds": 2.4,
        "synonyms": ["jump_out", "jump", "leap", "emerge", "spawn"],
        "compatible_morphologies": [
            MorphologyProfile.HUMANOID.value,
            MorphologyProfile.QUADRUPED.value,
            MorphologyProfile.WINGED.value,
            MorphologyProfile.TENTACLE.value,
            MorphologyProfile.FLOATING.value,
            MorphologyProfile.PUPPET_2_5D.value,
        ],
    },
    {
        "code": AnimationCode.JUMP_BACK.value,
        "label": "Voltar ao desenho",
        "duration_seconds": 1.8,
        "synonyms": ["jump_back", "return", "land_paper"],
        "compatible_morphologies": [
            MorphologyProfile.HUMANOID.value,
            MorphologyProfile.QUADRUPED.value,
            MorphologyProfile.WINGED.value,
            MorphologyProfile.TENTACLE.value,
            MorphologyProfile.FLOATING.value,
            MorphologyProfile.PUPPET_2_5D.value,
        ],
    },
    {
        "code": AnimationCode.WALK.value,
        "label": "Caminhar",
        "duration_seconds": 2.6,
        "synonyms": ["walk", "run", "trot", "move", "crawl"],
        "compatible_morphologies": [
            MorphologyProfile.HUMANOID.value,
            MorphologyProfile.QUADRUPED.value,
            MorphologyProfile.TENTACLE.value,
            MorphologyProfile.PUPPET_2_5D.value,
        ],
    },
    {
        "code": AnimationCode.DANCE.value,
        "label": "Dançar",
        "duration_seconds": 3.2,
        "synonyms": ["dance", "celebrate", "happy", "party"],
        "compatible_morphologies": [
            MorphologyProfile.HUMANOID.value,
            MorphologyProfile.QUADRUPED.value,
            MorphologyProfile.WINGED.value,
            MorphologyProfile.TENTACLE.value,
            MorphologyProfile.FLOATING.value,
            MorphologyProfile.PUPPET_2_5D.value,
        ],
    },
    {
        "code": AnimationCode.SPIN.value,
        "label": "Girar 360°",
        "duration_seconds": 2.0,
        "synonyms": ["spin", "turn", "rotate", "twirl"],
        "compatible_morphologies": [
            MorphologyProfile.HUMANOID.value,
            MorphologyProfile.QUADRUPED.value,
            MorphologyProfile.WINGED.value,
            MorphologyProfile.TENTACLE.value,
            MorphologyProfile.FLOATING.value,
            MorphologyProfile.PUPPET_2_5D.value,
        ],
    },
    {
        "code": AnimationCode.WAVE.value,
        "label": "Acenar",
        "duration_seconds": 2.2,
        "synonyms": ["wave", "greet", "hello", "wing_flap"],
        "compatible_morphologies": [
            MorphologyProfile.HUMANOID.value,
            MorphologyProfile.WINGED.value,
            MorphologyProfile.TENTACLE.value,
            MorphologyProfile.PUPPET_2_5D.value,
        ],
    },
]


def resolve_animations_for_character(
    morphology_profile: str,
    embedded_animations: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """
    Determina quais animações da biblioteca são compatíveis com o perfil morfológico
    do personagem e vincula automaticamente clips embutidos do GLB quando encontrados.
    Animações incompatíveis com a estrutura morfológica não são expostas ao aluno.
    """
    embedded = embedded_animations or []

    def _find_matching_clip(synonyms: List[str]) -> Optional[Dict[str, Any]]:
        for clip in embedded:
            clip_name_lower = str(clip.get("name", "")).lower()
            for syn in synonyms:
                if syn in clip_name_lower:
                    return clip
        return None

    resolved: List[Dict[str, Any]] = []
    for definition in ANIMATION_DEFINITIONS:
        matched_clip = _find_matching_clip(definition["synonyms"])
        is_compatible = morphology_profile in definition["compatible_morphologies"]

        # Só inclui se for compatível com a morfologia ou se o próprio GLB trouxer o clip explícito
        if not is_compatible and matched_clip is None:
            continue

        # jump_out e jump_back sempre utilizam orquestração espacial sobre a âncora da folha no Three.js
        # (podendo combinar o clip interno do esqueleto se existir)
        if matched_clip is not None and definition["code"] not in {
            AnimationCode.JUMP_OUT.value,
            AnimationCode.JUMP_BACK.value,
        }:
            source_type = "embedded_clip"
            clip_name = matched_clip["name"]
            duration = float(matched_clip.get("duration_seconds") or definition["duration_seconds"])
        else:
            source_type = "procedural_transform"
            clip_name = matched_clip["name"] if matched_clip else None
            duration = float(definition["duration_seconds"])

        resolved.append(
            {
                "code": definition["code"],
                "label": definition["label"],
                "source_type": source_type,
                "clip_name": clip_name,
                "compatible_morphologies": definition["compatible_morphologies"],
                "duration_seconds": duration,
                "is_enabled": True,
            }
        )

    return resolved
