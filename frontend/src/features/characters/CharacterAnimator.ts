import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import type { AnimationCode, AnimationOut, MorphologyProfile, RenderMode } from '../../types/api';

export interface LoadedCharacterAsset {
  rootGroup: THREE.Group;
  actorGroup: THREE.Group;
  portalRing: THREE.Mesh;
  mixer: THREE.AnimationMixer | null;
  clipsByName: Map<string, THREE.AnimationClip>;
}

/**
 * Constrói uma representação 2.5D em camadas de relevo a partir da textura recortada original
 * do aluno quando o modo fallback 2.5D está ativo ou antes da importação de um GLB externo.
 * Preserva 100% os traços e cores do desenho feito à mão.
 */
export async function build25DPuppetAsset(textureUrl: string): Promise<THREE.Group> {
  const loader = new THREE.TextureLoader();
  loader.setCrossOrigin('anonymous');
  const texture = await loader.loadAsync(textureUrl);
  texture.colorSpace = THREE.SRGBColorSpace;

  const img = texture.image as { width?: number; height?: number } | undefined;
  const aspect = img && img.width && img.height ? img.width / img.height : 0.8;
  const height = 0.9;
  const width = Math.max(0.45, Math.min(1.2, height * aspect));

  const puppetGroup = new THREE.Group();
  const layers = 5;
  const totalDepth = 0.055;

  for (let i = 0; i < layers; i++) {
    const zOffset = -totalDepth / 2 + (i / (layers - 1)) * totalDepth;
    const isOuter = i === 0 || i === layers - 1;
    const geo = new THREE.PlaneGeometry(width, height, 12, 16);
    // Move o pivô da geometria para a base (pés do personagem em y = 0)
    geo.translate(0, height / 2, 0);

    const mat = new THREE.MeshStandardMaterial({
      map: texture,
      transparent: true,
      alphaTest: 0.15,
      side: THREE.DoubleSide,
      roughness: 0.72,
      metalness: 0.04,
      color: isOuter ? 0xffffff : 0xe2e8f0,
    });

    const slice = new THREE.Mesh(geo, mat);
    slice.position.z = zOffset;
    slice.castShadow = true;
    puppetGroup.add(slice);
  }

  return puppetGroup;
}

/**
 * Carrega o ativo 3D (.glb) ou constrói o fallback híbrido 2.5D, normalizando a escala
 * e centralizando o pivô na base (y = 0) para pousar exatamente sobre a folha.
 */
export async function loadCharacterAsset(params: {
  renderMode: RenderMode;
  glbUrl: string | null;
  segmentedTextureUrl: string;
  targetHeight?: number;
}): Promise<LoadedCharacterAsset> {
  const targetHeight = params.targetHeight ?? 0.88;
  const rootGroup = new THREE.Group();
  const actorGroup = new THREE.Group();
  let mixer: THREE.AnimationMixer | null = null;
  const clipsByName = new Map<string, THREE.AnimationClip>();

  // Anel luminoso sutil na superfície da folha durante o efeito de salto ("portal de saída do papel")
  const ringGeo = new THREE.RingGeometry(0.18, 0.34, 36);
  ringGeo.rotateX(-Math.PI / 2);
  const ringMat = new THREE.MeshBasicMaterial({
    color: 0x3b82f6,
    transparent: true,
    opacity: 0.0,
    side: THREE.DoubleSide,
  });
  const portalRing = new THREE.Mesh(ringGeo, ringMat);
  portalRing.position.y = 0.005;
  rootGroup.add(portalRing);

  if (params.renderMode === '3d_glb' && params.glbUrl) {
    const gltfLoader = new GLTFLoader();
    gltfLoader.setCrossOrigin('anonymous');
    const gltf = await gltfLoader.loadAsync(params.glbUrl);
    const modelScene = gltf.scene;

    modelScene.traverse((child) => {
      if ((child as THREE.Mesh).isMesh) {
        const mesh = child as THREE.Mesh;
        mesh.castShadow = true;
        mesh.receiveShadow = true;
      }
    });

    // Normaliza escala e posiciona a base do modelo exatamente em y = 0
    const box = new THREE.Box3().setFromObject(modelScene);
    const size = new THREE.Vector3();
    const center = new THREE.Vector3();
    box.getSize(size);
    box.getCenter(center);

    const maxExtent = Math.max(size.x, size.y, size.z, 0.001);
    const scale = targetHeight / maxExtent;
    modelScene.scale.setScalar(scale);

    const scaledBox = new THREE.Box3().setFromObject(modelScene);
    const scaledCenter = new THREE.Vector3();
    scaledBox.getCenter(scaledCenter);
    modelScene.position.x -= scaledCenter.x;
    modelScene.position.z -= scaledCenter.z;
    modelScene.position.y -= scaledBox.min.y;

    actorGroup.add(modelScene);

    if (gltf.animations && gltf.animations.length > 0) {
      mixer = new THREE.AnimationMixer(modelScene);
      for (const clip of gltf.animations) {
        clipsByName.set(clip.name, clip);
      }
    }
  } else {
    const puppet = await build25DPuppetAsset(params.segmentedTextureUrl);
    actorGroup.add(puppet);
  }

  rootGroup.add(actorGroup);
  return { rootGroup, actorGroup, portalRing, mixer, clipsByName };
}

/**
 * Controlador de animações Three.js que orquestra:
 * - A sequência especial de saída do papel (`jump_out`) em 5 fases:
 *   1) Aparição achatada sobre o desenho
 *   2) Pequena preparação/antecipação
 *   3) Salto parabólico para fora do plano da folha
 *   4) Aterrissagem amortecida próxima ao papel
 *   5) Transição automática para o estado `idle`
 * - Animações embutidas (`THREE.AnimationMixer`) combinadas com transformações procedurais
 *   adaptadas ao perfil morfológico (`humanoid`, `quadruped`, `winged`, `tentacle`, `floating`, `2.5d_puppet`).
 */
export class CharacterAnimator {
  private asset: LoadedCharacterAsset;
  private morphology: MorphologyProfile;
  private availableAnimations: AnimationOut[];
  private currentCode: AnimationCode = 'idle';
  private elapsedInState = 0;
  private activeClipAction: THREE.AnimationAction | null = null;
  private onStateChange?: (newCode: AnimationCode) => void;

  constructor(
    asset: LoadedCharacterAsset,
    morphology: MorphologyProfile,
    availableAnimations: AnimationOut[],
    onStateChange?: (newCode: AnimationCode) => void
  ) {
    this.asset = asset;
    this.morphology = morphology;
    this.availableAnimations = availableAnimations;
    this.onStateChange = onStateChange;
    this.play('idle');
  }

  public getCurrentAnimation(): AnimationCode {
    return this.currentCode;
  }

  public play(code: AnimationCode): void {
    this.currentCode = code;
    this.elapsedInState = 0;

    // Reseta transformações procedurais base antes da nova animação
    const actor = this.asset.actorGroup;
    actor.position.set(0, 0, 0);
    actor.rotation.set(0, 0, 0);
    actor.scale.set(1, 1, 1);
    (this.asset.portalRing.material as THREE.MeshBasicMaterial).opacity = 0;

    // Aciona clip embutido do esqueleto glTF caso exista vínculo
    if (this.asset.mixer) {
      const animMeta = this.availableAnimations.find((a) => a.code === code);
      const desiredClipName = animMeta?.clip_name;
      let clip = desiredClipName ? this.asset.clipsByName.get(desiredClipName) : undefined;
      if (!clip && code === 'idle') {
        for (const [name, candidate] of this.asset.clipsByName.entries()) {
          if (name.toLowerCase().includes('idle')) {
            clip = candidate;
            break;
          }
        }
      }

      if (this.activeClipAction) {
        this.activeClipAction.fadeOut(0.2);
        this.activeClipAction = null;
      }

      if (clip) {
        const action = this.asset.mixer.clipAction(clip);
        action.reset().fadeIn(0.2).play();
        this.activeClipAction = action;
      }
    }

    this.onStateChange?.(code);
  }

  public update(deltaSeconds: number): void {
    const dt = Math.min(deltaSeconds, 0.1);
    this.elapsedInState += dt;
    const t = this.elapsedInState;

    if (this.asset.mixer) {
      this.asset.mixer.update(dt);
    }

    const actor = this.asset.actorGroup;
    const ringMat = this.asset.portalRing.material as THREE.MeshBasicMaterial;

    switch (this.currentCode) {
      case 'jump_out': {
        // Fase 1 (0.00s - 0.35s): Surge colado ao plano da folha
        if (t < 0.35) {
          const p = t / 0.35;
          actor.position.set(0, 0, 0);
          actor.scale.set(0.85 + 0.15 * p, 0.06 + 0.25 * p, 0.85 + 0.15 * p);
          ringMat.opacity = 0.75 * p;
          this.asset.portalRing.scale.setScalar(0.7 + 0.4 * p);
        }
        // Fase 2 (0.35s - 0.65s): Pequena preparação (squash de impulso na folha)
        else if (t < 0.65) {
          const p = (t - 0.35) / 0.3;
          actor.position.set(0, 0, 0);
          actor.scale.set(1.12 - 0.05 * p, 0.31 + 0.35 * p, 1.12);
          actor.rotation.x = 0.15 * Math.sin(p * Math.PI);
          ringMat.opacity = 0.8;
        }
        // Fase 3 (0.65s - 1.65s): Salto parabólico saindo do papel para frente (+Z e +Y)
        else if (t < 1.65) {
          const p = (t - 0.65) / 1.0;
          const arcY = Math.sin(p * Math.PI) * 0.68;
          const forwardZ = 0.18 * p;
          actor.position.set(0, arcY, forwardZ);
          actor.scale.set(0.95, 1.08, 0.95);
          actor.rotation.x = -0.18 * Math.sin(p * Math.PI);
          actor.rotation.y = Math.sin(p * Math.PI) * 0.22;
          ringMat.opacity = Math.max(0, 0.8 * (1 - p));
          this.asset.portalRing.scale.setScalar(1.1 + 0.7 * p);
        }
        // Fase 4 (1.65s - 2.20s): Aterrissagem amortecida em posição virtual próxima ao papel
        else if (t < 2.2) {
          const p = (t - 1.65) / 0.55;
          const squash = Math.sin(p * Math.PI) * 0.14;
          actor.position.set(0, 0, 0.18);
          actor.scale.set(1 + squash, 1 - squash, 1 + squash);
          actor.rotation.set(0, 0, 0);
          ringMat.opacity = 0;
        }
        // Fase 5 (>= 2.20s): Entra automaticamente no estado de espera (idle)
        else {
          this.play('idle');
        }
        break;
      }

      case 'jump_back': {
        if (t < 1.1) {
          const p = t / 1.1;
          const arcY = Math.sin(p * Math.PI) * 0.52;
          actor.position.set(0, arcY, 0.18 * (1 - p));
          actor.scale.set(1, 1 - 0.88 * Math.pow(p, 2), 1);
          ringMat.opacity = 0.65 * Math.sin(p * Math.PI);
        } else if (t < 1.8) {
          actor.position.set(0, 0.01, 0);
          actor.scale.set(1, 0.08, 1);
          ringMat.opacity = Math.max(0, 0.5 * (1 - (t - 1.1) / 0.7));
        } else {
          this.play('idle');
        }
        break;
      }

      case 'idle': {
        if (this.morphology === 'floating') {
          actor.position.y = 0.12 + Math.sin(t * 2.2) * 0.06;
          actor.rotation.z = Math.sin(t * 1.4) * 0.05;
        } else if (this.morphology === 'winged') {
          actor.position.y = 0.04 + Math.abs(Math.sin(t * 3.2)) * 0.05;
          actor.scale.x = 1 + Math.sin(t * 6.4) * 0.04;
        } else if (this.morphology === 'tentacle') {
          actor.rotation.z = Math.sin(t * 2.0) * 0.07;
          actor.scale.y = 1 + Math.sin(t * 2.5) * 0.035;
        } else {
          actor.scale.y = 1 + Math.sin(t * 2.6) * 0.025;
          actor.scale.x = 1 - Math.sin(t * 2.6) * 0.012;
          actor.rotation.y = Math.sin(t * 1.1) * 0.06;
        }
        break;
      }

      case 'walk': {
        const speed = this.morphology === 'quadruped' ? 3.4 : 2.4;
        const radiusX = 0.22;
        const radiusZ = 0.12;
        const angle = t * 1.4;
        const nextX = Math.sin(angle) * radiusX;
        const nextZ = Math.sin(angle * 2) * radiusZ;
        const dx = nextX - actor.position.x;
        const dz = nextZ - actor.position.z;
        actor.position.x = nextX;
        actor.position.z = nextZ;
        actor.position.y = Math.abs(Math.sin(t * speed * 2)) * 0.055;
        if (Math.abs(dx) + Math.abs(dz) > 0.0001) {
          actor.rotation.y = Math.atan2(dx, dz) * 0.35;
        }
        actor.rotation.z = Math.sin(t * speed * 2) * 0.06;
        break;
      }

      case 'dance': {
        const beat = t * 5.2;
        actor.position.y = Math.abs(Math.sin(beat)) * 0.14;
        actor.position.x = Math.sin(beat * 0.5) * 0.12;
        actor.rotation.y = Math.sin(beat * 0.5) * 0.45;
        actor.rotation.z = Math.cos(beat) * 0.11;
        const pulse = Math.sin(beat * 2) * 0.05;
        actor.scale.set(1 + pulse, 1 - pulse * 0.7, 1 + pulse);
        break;
      }

      case 'spin': {
        const duration = 1.8;
        const p = (t % duration) / duration;
        const eased = 1 - Math.pow(1 - p, 3);
        actor.rotation.y = eased * Math.PI * 2;
        actor.position.y = Math.sin(p * Math.PI) * 0.16;
        break;
      }

      case 'wave': {
        actor.rotation.z = Math.sin(t * 7.5) * 0.13;
        actor.rotation.y = Math.sin(t * 2.5) * 0.18;
        actor.position.y = Math.abs(Math.sin(t * 3.75)) * 0.04;
        actor.scale.y = 1 + Math.sin(t * 7.5) * 0.03;
        break;
      }
    }
  }
}
