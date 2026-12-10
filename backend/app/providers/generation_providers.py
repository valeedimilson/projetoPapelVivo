from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, List

from app.core.config import get_settings


class ProviderNotConfiguredError(RuntimeError):
    """Levantada quando um provedor externo ainda não está configurado ou autorizado."""


@dataclass
class ProviderDescriptor:
    provider_id: str
    display_name: str
    is_available: bool
    is_configured: bool
    requires_paid_api: bool
    privacy_policy_accepted: bool
    status_label: str
    message: str


class Base3DGenerationProvider(ABC):
    provider_id: str
    display_name: str
    requires_paid_api: bool

    @abstractmethod
    def get_status(self) -> ProviderDescriptor:
        raise NotImplementedError

    @abstractmethod
    def request_generation(self, image_bytes: bytes, character_id: str) -> Dict[str, str]:
        raise NotImplementedError


class ManualGLBProvider(Base3DGenerationProvider):
    """
    Provedor ativo no MVP (Fase 1): permite que o administrador importe arquivos GLB/glTF
    gerados gratuitamente em plataformas externas (Tripo Studio web, Meshy gratuito ou Hunyuan3D)
    sem custo de API.
    """

    provider_id = "manual_glb"
    display_name = "Importação Manual GLB/glTF (MVP Gratuito)"
    requires_paid_api = False

    def get_status(self) -> ProviderDescriptor:
        return ProviderDescriptor(
            provider_id=self.provider_id,
            display_name=self.display_name,
            is_available=True,
            is_configured=True,
            requires_paid_api=False,
            privacy_policy_accepted=True,
            status_label="Ativo (Gratuito)",
            message=(
                "Pronto para uso. Gere o modelo gratuitamente no Tripo Studio, Meshy ou Hunyuan3D "
                "e importe o arquivo .glb no Painel Administrativo."
            ),
        )

    def request_generation(self, image_bytes: bytes, character_id: str) -> Dict[str, str]:
        return {
            "mode": "manual_waiting",
            "character_id": character_id,
            "detail": "Aguardando importação manual do arquivo GLB pelo administrador.",
        }


class TripoProvider(Base3DGenerationProvider):
    """
    Adaptador preparado para integração futura (Fase 3) com a Tripo 3D API.
    Não simula nem inventa chamadas externas quando não configurado.
    """

    provider_id = "tripo"
    display_name = "Tripo 3D API (Fase 3)"
    requires_paid_api = True

    def get_status(self) -> ProviderDescriptor:
        settings = get_settings()
        has_key = bool(settings.TRIPO_API_KEY.strip())
        policy_ok = bool(settings.TRIPO_PRIVACY_POLICY_ACCEPTED and settings.ALLOW_EXTERNAL_AI_PROVIDERS)
        is_ready = False  # Bloqueado deliberadamente na Fase 1 conforme regra de execução

        if not has_key:
            msg = "Indisponível na Fase 1 (MVP gratuito): chave TRIPO_API_KEY não configurada."
            label = "Não configurado"
        elif not policy_ok:
            msg = "Bloqueado por política de privacidade: envio externo desabilitado."
            label = "Bloqueado (Privacidade)"
        else:
            msg = "Conector preparado para Fase 3. Execução paga permanece desativada no MVP."
            label = "Desativado no MVP"

        return ProviderDescriptor(
            provider_id=self.provider_id,
            display_name=self.display_name,
            is_available=is_ready,
            is_configured=has_key,
            requires_paid_api=True,
            privacy_policy_accepted=policy_ok,
            status_label=label,
            message=msg,
        )

    def request_generation(self, image_bytes: bytes, character_id: str) -> Dict[str, str]:
        raise ProviderNotConfiguredError(
            "TripoProvider não está habilitado no MVP gratuito (Fase 1). Utilize ManualGLBProvider."
        )


class MeshyProvider(Base3DGenerationProvider):
    """
    Adaptador preparado para integração futura (Fase 3) com a Meshy API.
    Não simula nem inventa chamadas externas quando não configurado.
    """

    provider_id = "meshy"
    display_name = "Meshy Image-to-3D API (Fase 3)"
    requires_paid_api = True

    def get_status(self) -> ProviderDescriptor:
        settings = get_settings()
        has_key = bool(settings.MESHY_API_KEY.strip())
        policy_ok = bool(settings.MESHY_PRIVACY_POLICY_ACCEPTED and settings.ALLOW_EXTERNAL_AI_PROVIDERS)

        if not has_key:
            msg = "Indisponível na Fase 1 (MVP gratuito): chave MESHY_API_KEY não configurada."
            label = "Não configurado"
        elif not policy_ok:
            msg = "Bloqueado por política de privacidade: envio externo desabilitado."
            label = "Bloqueado (Privacidade)"
        else:
            msg = "Conector preparado para Fase 3. Execução paga permanece desativada no MVP."
            label = "Desativado no MVP"

        return ProviderDescriptor(
            provider_id=self.provider_id,
            display_name=self.display_name,
            is_available=False,
            is_configured=has_key,
            requires_paid_api=True,
            privacy_policy_accepted=policy_ok,
            status_label=label,
            message=msg,
        )

    def request_generation(self, image_bytes: bytes, character_id: str) -> Dict[str, str]:
        raise ProviderNotConfiguredError(
            "MeshyProvider não está habilitado no MVP gratuito (Fase 1). Utilize ManualGLBProvider."
        )


PROVIDERS_REGISTRY: Dict[str, Base3DGenerationProvider] = {
    ManualGLBProvider.provider_id: ManualGLBProvider(),
    TripoProvider.provider_id: TripoProvider(),
    MeshyProvider.provider_id: MeshyProvider(),
}


def list_provider_statuses() -> List[ProviderDescriptor]:
    return [provider.get_status() for provider in PROVIDERS_REGISTRY.values()]


def get_provider(provider_id: str) -> Base3DGenerationProvider:
    provider = PROVIDERS_REGISTRY.get(provider_id)
    if provider is None:
        raise KeyError(f"Provedor 3D desconhecido: {provider_id}")
    return provider
