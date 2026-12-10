import React, { useEffect, useRef, useState } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import type {
  AnimationCode,
  AnimationOut,
  ArticulatedPartOut,
  MorphologyProfile,
  RenderMode,
} from '../../types/api';
import { CharacterAnimator, loadCharacterAsset } from './CharacterAnimator';

interface Character3DViewerProps {
  renderMode: RenderMode;
  glbUrl: string | null;
  segmentedTextureUrl: string;
  articulatedParts?: ArticulatedPartOut[];
  paperReferenceUrl: string;
  morphologyProfile: MorphologyProfile;
  animations: AnimationOut[];
  selectedAnimation: AnimationCode;
  onAnimationChange?: (code: AnimationCode) => void;
}

export const Character3DViewer: React.FC<Character3DViewerProps> = ({
  renderMode,
  glbUrl,
  segmentedTextureUrl,
  articulatedParts,
  paperReferenceUrl,
  morphologyProfile,
  animations,
  selectedAnimation,
  onAnimationChange,
}) => {
  const mountRef = useRef<HTMLDivElement | null>(null);
  const animatorRef = useRef<CharacterAnimator | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    const container = mountRef.current;
    if (!container) return;

    let disposed = false;
    let rafId = 0;

    setLoading(true);
    setLoadError(null);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(
      42,
      container.clientWidth / Math.max(container.clientHeight, 1),
      0.05,
      30
    );
    camera.position.set(0, 0.95, 2.15);

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setSize(container.clientWidth, container.clientHeight);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.shadowMap.enabled = true;
    renderer.outputColorSpace = THREE.SRGBColorSpace;

    container.innerHTML = '';
    container.appendChild(renderer.domElement);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.target.set(0, 0.45, 0);
    controls.enableDamping = true;
    controls.minDistance = 0.9;
    controls.maxDistance = 4.5;
    controls.maxPolarAngle = Math.PI * 0.49;

    // Iluminação equilibrada para realçar cores de lápis/canetinha
    const hemiLight = new THREE.HemisphereLight(0xffffff, 0xcbd5e1, 1.35);
    scene.add(hemiLight);

    const dirLight = new THREE.DirectionalLight(0xffffff, 1.45);
    dirLight.position.set(1.8, 3.2, 2.2);
    dirLight.castShadow = true;
    dirLight.shadow.mapSize.set(1024, 1024);
    scene.add(dirLight);

    // Folha de papel virtual sob o personagem para contextualizar o efeito "saindo do papel"
    const paperGroup = new THREE.Group();
    const paperGeo = new THREE.PlaneGeometry(1.15, 1.45);
    paperGeo.rotateX(-Math.PI / 2);
    const paperMat = new THREE.MeshStandardMaterial({
      color: 0xffffff,
      roughness: 0.92,
      metalness: 0.0,
    });
    const paperMesh = new THREE.Mesh(paperGeo, paperMat);
    paperMesh.receiveShadow = true;
    paperGroup.add(paperMesh);
    scene.add(paperGroup);

    const texLoader = new THREE.TextureLoader();
    texLoader.setCrossOrigin('anonymous');
    texLoader.load(
      paperReferenceUrl,
      (paperTex) => {
        if (disposed) return;
        paperTex.colorSpace = THREE.SRGBColorSpace;
        paperMat.map = paperTex;
        paperMat.needsUpdate = true;
      },
      undefined,
      () => {
        // mantém folha branca limpa caso falhe carregamento secundário
      }
    );

    loadCharacterAsset({
      renderMode,
      glbUrl,
      segmentedTextureUrl,
      articulatedParts,
    })
      .then((asset) => {
        if (disposed) return;
        scene.add(asset.rootGroup);
        const animator = new CharacterAnimator(asset, morphologyProfile, animations, (nextCode) => {
          onAnimationChange?.(nextCode);
        });
        animator.play(selectedAnimation);
        animatorRef.current = animator;
        setLoading(false);
      })
      .catch((err) => {
        if (disposed) return;
        setLoadError(
          err instanceof Error ? err.message : 'Não foi possível carregar a pré-visualização 3D.'
        );
        setLoading(false);
      });

    const clock = new THREE.Clock();
    const renderLoop = () => {
      if (disposed) return;
      rafId = window.requestAnimationFrame(renderLoop);
      const dt = clock.getDelta();
      animatorRef.current?.update(dt);
      controls.update();
      renderer.render(scene, camera);
    };
    renderLoop();

    const handleResize = () => {
      if (!container || disposed) return;
      const w = container.clientWidth;
      const h = Math.max(container.clientHeight, 1);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
    };
    window.addEventListener('resize', handleResize);

    return () => {
      disposed = true;
      window.removeEventListener('resize', handleResize);
      window.cancelAnimationFrame(rafId);
      animatorRef.current = null;
      controls.dispose();
      renderer.dispose();
    };
  }, [renderMode, glbUrl, segmentedTextureUrl, paperReferenceUrl, morphologyProfile, articulatedParts]);

  useEffect(() => {
    if (animatorRef.current && animatorRef.current.getCurrentAnimation() !== selectedAnimation) {
      animatorRef.current.play(selectedAnimation);
    }
  }, [selectedAnimation]);

  return (
    <div className="viewer-stage">
      <div ref={mountRef} style={{ width: '100%', height: '100%' }} />
      {loading && (
        <div
          style={{
            position: 'absolute',
            inset: 0,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            background: 'rgba(248, 250, 252, 0.72)',
            fontWeight: 700,
            color: '#1e40af',
          }}
        >
          Carregando personagem 3D...
        </div>
      )}
      {loadError && (
        <div
          style={{
            position: 'absolute',
            inset: '1rem',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          <div className="alert-box alert-error">{loadError}</div>
        </div>
      )}
    </div>
  );
};
