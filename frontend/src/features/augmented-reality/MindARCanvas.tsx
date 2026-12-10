import React, { useEffect, useRef } from 'react';
import * as THREE from 'three';
import { MindARThree } from 'mind-ar/dist/mindar-image-three.prod.js';
import type { ARTargetOut, AnimationCode } from '../../types/api';
import { CharacterAnimator, loadCharacterAsset } from '../characters/CharacterAnimator';

interface MindARCanvasProps {
  targetData: ARTargetOut;
  activeAnimation: AnimationCode;
  replayNonce: number;
  onTrackingChange: (isTracking: boolean) => void;
  onAnimationAutoSwitch: (code: AnimationCode) => void;
  onError: (message: string) => void;
  onReady: () => void;
}

export const MindARCanvas: React.FC<MindARCanvasProps> = ({
  targetData,
  activeAnimation,
  replayNonce,
  onTrackingChange,
  onAnimationAutoSwitch,
  onError,
  onReady,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const animatorRef = useRef<CharacterAnimator | null>(null);

  useEffect(() => {
    const container = containerRef.current;
    if (!container || !targetData.mindar_target_url) return;

    let cancelled = false;
    let mindarThree: MindARThree | null = null;

    const startARSession = async () => {
      try {
        mindarThree = new MindARThree({
          container,
          imageTargetSrc: targetData.mindar_target_url!,
          maxTrack: 1,
          uiLoading: 'no',
          uiScanning: 'no',
          uiError: 'no',
          filterMinCF: 0.001,
          filterBeta: 0.01,
        });

        const { renderer, scene, camera } = mindarThree;
        renderer.outputColorSpace = THREE.SRGBColorSpace;

        const hemiLight = new THREE.HemisphereLight(0xffffff, 0x94a3b8, 1.45);
        scene.add(hemiLight);

        const dirLight = new THREE.DirectionalLight(0xffffff, 1.5);
        dirLight.position.set(1.2, 2.2, 2.5);
        scene.add(dirLight);

        const anchor = mindarThree.addAnchor(0);

        const loadedAsset = await loadCharacterAsset({
          renderMode: targetData.render_mode,
          glbUrl: targetData.glb_url,
          segmentedTextureUrl: targetData.segmented_texture_url || targetData.reference_image_url,
          articulatedParts: targetData.articulated_parts,
          targetHeight: 0.95,
        });

        if (cancelled) return;

        // No MindAR, o plano da folha reconhecida fica em XY com a normal (+Z) saindo da folha.
        // Rotacionamos +90° em X para que o eixo +Y do personagem aponte para fora da folha!
        loadedAsset.rootGroup.rotation.x = Math.PI / 2;
        anchor.group.add(loadedAsset.rootGroup);

        const animator = new CharacterAnimator(
          loadedAsset,
          targetData.morphology_profile,
          targetData.animations,
          (nextCode) => onAnimationAutoSwitch(nextCode)
        );
        animatorRef.current = animator;

        anchor.onTargetFound = () => {
          onTrackingChange(true);
          // Executa automaticamente o salto para fora do papel ao reconhecer a folha!
          animator.play('jump_out');
        };

        anchor.onTargetLost = () => {
          onTrackingChange(false);
        };

        await mindarThree.start();
        if (cancelled) {
          mindarThree.stop();
          return;
        }

        onReady();

        const clock = new THREE.Clock();
        renderer.setAnimationLoop(() => {
          const dt = clock.getDelta();
          animatorRef.current?.update(dt);
          renderer.render(scene, camera);
        });
      } catch (err) {
        if (!cancelled) {
          onError(
            err instanceof Error
              ? `Não foi possível iniciar o rastreamento AR: ${err.message}`
              : 'Erro ao iniciar câmera ou WebGL para Realidade Aumentada.'
          );
        }
      }
    };

    startARSession();

    return () => {
      cancelled = true;
      animatorRef.current = null;
      if (mindarThree) {
        try {
          mindarThree.renderer.setAnimationLoop(null);
          mindarThree.stop();
        } catch {
          // ignora erro de parada durante desmontagem
        }
      }
      if (container) {
        container.innerHTML = '';
      }
    };
  }, [targetData.mindar_target_url, targetData.character_id]);

  useEffect(() => {
    if (animatorRef.current && animatorRef.current.getCurrentAnimation() !== activeAnimation) {
      animatorRef.current.play(activeAnimation);
    }
  }, [activeAnimation]);

  useEffect(() => {
    if (replayNonce > 0 && animatorRef.current) {
      animatorRef.current.play('jump_out');
    }
  }, [replayNonce]);

  return <div ref={containerRef} className="ar-viewport" />;
};
