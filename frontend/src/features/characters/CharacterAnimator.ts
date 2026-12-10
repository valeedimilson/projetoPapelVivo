import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import type {
  AnimationCode,
  AnimationOut,
  ArticulatedPartOut,
  MorphologyProfile,
  RenderMode,
} from '../../types/api';
import { buildSolidExtrudedCutoutMesh } from './extrudeCutoutMesh';

export interface ArticulatedJointHandle {
  partId: string;
  semanticLabel: string;
  side: string | null;
  pivotGroup: THREE.Group;
  baseX: number;
  baseY: number;
  baseZ: number;
  index: number;
}

export interface LoadedCharacterAsset {
  rootGroup: THREE.Group;
  actorGroup: THREE.Group;
  portalRing: THREE.Mesh;
  mixer: THREE.AnimationMixer | null;
  clipsByName: Map<string, THREE.AnimationClip>;
  articulatedJoints: ArticulatedJointHandle[];
}

/**
 * Constrói uma marionete 2.5D em camadas de relevo:
 * - Quando `articulatedParts` com `cutout_url` estão disponíveis (Fase 2), monta cada
 *   parte anatômica ou não-humana (`head`, `body`, `left_arm`, `right_arm`, `left_leg`,
 *   `right_leg`, `wings`, `tail`, `tentacles`, `eyes`, `custom_structure`) em seu próprio
 *   `THREE.Group` posicionado exatamente no pivô da junta (`pivot_norm`), permitindo
 *   animação articulada independente sem perder 1 único traço do desenho original!
 * - Caso não haja sub-partes recortadas, utiliza a silhueta completa em relevo multicamada.
 */
export async function build25DPuppetAsset(
  textureUrl: string,
  articulatedParts?: ArticulatedPartOut[],
  targetHeight = 0.9
): Promise<{ group: THREE.Group; joints: ArticulatedJointHandle[] }> {
  const loader = new THREE.TextureLoader();
  loader.setCrossOrigin('anonymous');

  const usableParts = (articulatedParts || []).filter((p) => Boolean(p.cutout_url));

  if (usableParts.length >= 2) {
    const loadedTextures = await Promise.all(
      usableParts.map(async (part) => {
        const tex = await loader.loadAsync(part.cutout_url!);
        tex.colorSpace = THREE.SRGBColorSpace;
        return { part, tex };
      })
    );

    const firstImg = loadedTextures[0].tex.image as { width?: number; height?: number } | undefined;
    const aspect = firstImg && firstImg.width && firstImg.height ? firstImg.width / firstImg.height : 0.8;
    const height = targetHeight;
    const width = Math.max(0.45, Math.min(1.25, height * aspect));

    const puppetGroup = new THREE.Group();
    const joints: ArticulatedJointHandle[] = [];

    loadedTextures.forEach(({ part, tex }, idx) => {
      const px = part.pivot_norm?.[0] ?? 0.5;
      const py = part.pivot_norm?.[1] ?? 0.5;

      // Coordenadas do pivô no espaço do personagem em pé sobre y = 0.
      // Mantemos Z praticamente no mesmo plano (sub-milimétrico 0.0008 apenas para evitar z-fighting na junta)
      // para que na visão lateral o personagem seja um único corpo sólido contínuo!
      const jointX = (px - 0.5) * width;
      const jointY = (1.0 - py) * height;
      const jointZ = (part.z_layer ?? 0) * 0.0008;

      const pivotGroup = new THREE.Group();
      pivotGroup.name = `part_${part.part_id}`;
      pivotGroup.position.set(jointX, jointY, jointZ);

      const solidPartMesh = buildSolidExtrudedCutoutMesh(tex, {
        width,
        height,
        pivotOffsetX: -jointX,
        pivotOffsetY: -jointY,
        depth: 0.022,
      });

      if (solidPartMesh) {
        pivotGroup.add(solidPartMesh);
      }

      puppetGroup.add(pivotGroup);
      joints.push({
        partId: part.part_id,
        semanticLabel: part.semantic_label,
        side: part.side ?? null,
        pivotGroup,
        baseX: jointX,
        baseY: jointY,
        baseZ: jointZ,
        index: idx,
      });
    });

    return { group: puppetGroup, joints };
  }

  // Fallback de silhueta única como volume 3D extrudado fechado (sem planos triplicados)
  const texture = await loader.loadAsync(textureUrl);
  texture.colorSpace = THREE.SRGBColorSpace;

  const img = texture.image as { width?: number; height?: number } | undefined;
  const aspect = img && img.width && img.height ? img.width / img.height : 0.8;
  const height = targetHeight;
  const width = Math.max(0.45, Math.min(1.2, height * aspect));

  const puppetGroup = new THREE.Group();
  const solidSilhouette = buildSolidExtrudedCutoutMesh(texture, {
    width,
    height,
    pivotOffsetX: 0,
    pivotOffsetY: 0,
    depth: 0.026,
  });

  if (solidSilhouette) {
    puppetGroup.add(solidSilhouette);
  }

  return { group: puppetGroup, joints: [] };
}

export async function loadCharacterAsset(params: {
  renderMode: RenderMode;
  glbUrl: string | null;
  segmentedTextureUrl: string;
  articulatedParts?: ArticulatedPartOut[];
  targetHeight?: number;
}): Promise<LoadedCharacterAsset> {
  const targetHeight = params.targetHeight ?? 0.88;
  const rootGroup = new THREE.Group();
  const actorGroup = new THREE.Group();
  let mixer: THREE.AnimationMixer | null = null;
  const clipsByName = new Map<string, THREE.AnimationClip>();
  let articulatedJoints: ArticulatedJointHandle[] = [];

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
    const built = await build25DPuppetAsset(
      params.segmentedTextureUrl,
      params.articulatedParts,
      targetHeight
    );
    actorGroup.add(built.group);
    articulatedJoints = built.joints;
  }

  rootGroup.add(actorGroup);
  return { rootGroup, actorGroup, portalRing, mixer, clipsByName, articulatedJoints };
}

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

  private resetJoints(): void {
    for (const j of this.asset.articulatedJoints) {
      j.pivotGroup.position.set(j.baseX, j.baseY, j.baseZ);
      j.pivotGroup.rotation.set(0, 0, 0);
      j.pivotGroup.scale.set(1, 1, 1);
    }
  }

  public play(code: AnimationCode): void {
    this.currentCode = code;
    this.elapsedInState = 0;

    const actor = this.asset.actorGroup;
    actor.position.set(0, 0, 0);
    actor.rotation.set(0, 0, 0);
    actor.scale.set(1, 1, 1);
    (this.asset.portalRing.material as THREE.MeshBasicMaterial).opacity = 0;
    this.resetJoints();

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

  /**
   * Articula individualmente cada parte recortada (cabeça, braços, pernas, asas,
   * tentáculos, cauda, olhos) em torno do seu pivô anatômico durante a animação ativa.
   */
  private updateArticulatedJoints(t: number): void {
    if (this.asset.articulatedJoints.length === 0) return;

    for (const joint of this.asset.articulatedJoints) {
      const g = joint.pivotGroup;
      const sideSign = joint.side === 'left' ? -1 : 1;

      // Piscar natural periódico para zonas de olhos
      if (joint.semanticLabel === 'eyes') {
        const blinkCycle = t % 3.4;
        const blink = blinkCycle > 3.22 ? 0.18 : 1.0;
        g.scale.set(1, blink, 1);
        continue;
      }

      switch (this.currentCode) {
        case 'idle': {
          if (joint.semanticLabel === 'head') {
            g.rotation.z = Math.sin(t * 2.0) * 0.055;
          } else if (joint.semanticLabel === 'left_arm' || joint.semanticLabel === 'right_arm') {
            g.rotation.z = sideSign * (0.04 + Math.sin(t * 2.2) * 0.05);
          } else if (joint.semanticLabel === 'wings') {
            g.rotation.y = sideSign * Math.sin(t * 4.5) * 0.24;
            g.rotation.z = sideSign * Math.sin(t * 4.5) * 0.12;
          } else if (joint.semanticLabel === 'tentacles') {
            g.rotation.z = Math.sin(t * 3.0 + joint.index * 1.1) * 0.16;
          } else if (joint.semanticLabel === 'tail') {
            g.rotation.z = Math.sin(t * 3.8) * 0.18;
          }
          break;
        }

        case 'wave': {
          if (joint.semanticLabel === 'right_arm') {
            g.rotation.z = 0.42 + Math.sin(t * 9.0) * 0.38;
          } else if (joint.semanticLabel === 'left_arm') {
            g.rotation.z = -0.08 + Math.sin(t * 3.0) * 0.06;
          } else if (joint.semanticLabel === 'head') {
            g.rotation.z = -0.10 + Math.sin(t * 4.5) * 0.08;
          } else if (joint.semanticLabel === 'wings') {
            g.rotation.z = sideSign * (0.18 + Math.sin(t * 8.0) * 0.25);
          } else if (joint.semanticLabel === 'tentacles') {
            g.rotation.z = Math.sin(t * 6.5 + joint.index * 0.8) * 0.28;
          }
          break;
        }

        case 'walk': {
          const cycle = t * 6.0;
          if (joint.semanticLabel === 'left_leg') {
            g.rotation.z = Math.sin(cycle) * 0.28;
          } else if (joint.semanticLabel === 'right_leg') {
            g.rotation.z = -Math.sin(cycle) * 0.28;
          } else if (joint.semanticLabel === 'left_arm') {
            g.rotation.z = -Math.sin(cycle) * 0.22;
          } else if (joint.semanticLabel === 'right_arm') {
            g.rotation.z = Math.sin(cycle) * 0.22;
          } else if (joint.semanticLabel === 'head') {
            g.rotation.z = Math.sin(cycle * 0.5) * 0.06;
          } else if (joint.semanticLabel === 'tail') {
            g.rotation.z = Math.sin(cycle * 1.5) * 0.22;
          } else if (joint.semanticLabel === 'tentacles') {
            g.rotation.z = Math.sin(cycle + joint.index * 1.2) * 0.26;
          }
          break;
        }

        case 'dance': {
          const beat = t * 6.2;
          if (joint.semanticLabel === 'head') {
            g.rotation.z = Math.sin(beat) * 0.16;
          } else if (joint.semanticLabel === 'left_arm' || joint.semanticLabel === 'right_arm') {
            g.rotation.z = sideSign * (0.32 + Math.sin(beat + sideSign) * 0.34);
          } else if (joint.semanticLabel === 'left_leg' || joint.semanticLabel === 'right_leg') {
            g.rotation.z = sideSign * Math.max(0, Math.sin(beat * 0.5 + sideSign)) * 0.24;
          } else if (joint.semanticLabel === 'wings') {
            g.rotation.y = sideSign * Math.sin(beat * 1.5) * 0.35;
          } else if (joint.semanticLabel === 'tentacles') {
            g.rotation.z = Math.sin(beat + joint.index * 0.9) * 0.32;
          } else if (joint.semanticLabel === 'tail') {
            g.rotation.z = Math.cos(beat) * 0.30;
          }
          break;
        }

        case 'jump_out': {
          // Abre braços/asas durante o salto parabólico para fora da folha
          const inAir = t >= 0.65 && t < 1.65 ? Math.sin(((t - 0.65) / 1.0) * Math.PI) : 0;
          if (joint.semanticLabel === 'left_arm' || joint.semanticLabel === 'right_arm') {
            g.rotation.z = sideSign * inAir * 0.52;
          } else if (joint.semanticLabel === 'wings') {
            g.rotation.y = sideSign * Math.sin(t * 12.0) * 0.38 * inAir;
          } else if (joint.semanticLabel === 'left_leg' || joint.semanticLabel === 'right_leg') {
            g.rotation.z = -sideSign * inAir * 0.18;
          } else if (joint.semanticLabel === 'tentacles') {
            g.rotation.z = Math.sin(t * 8.0 + joint.index) * 0.25 * inAir;
          }
          break;
        }

        default:
          this.resetJoints();
          break;
      }
    }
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
        if (t < 0.35) {
          const p = t / 0.35;
          actor.position.set(0, 0, 0);
          actor.scale.set(0.85 + 0.15 * p, 0.06 + 0.25 * p, 0.85 + 0.15 * p);
          ringMat.opacity = 0.75 * p;
          this.asset.portalRing.scale.setScalar(0.7 + 0.4 * p);
        } else if (t < 0.65) {
          const p = (t - 0.35) / 0.3;
          actor.position.set(0, 0, 0);
          actor.scale.set(1.12 - 0.05 * p, 0.31 + 0.35 * p, 1.12);
          actor.rotation.x = 0.15 * Math.sin(p * Math.PI);
          ringMat.opacity = 0.8;
        } else if (t < 1.65) {
          const p = (t - 0.65) / 1.0;
          const arcY = Math.sin(p * Math.PI) * 0.68;
          const forwardZ = 0.18 * p;
          actor.position.set(0, arcY, forwardZ);
          actor.scale.set(0.95, 1.08, 0.95);
          actor.rotation.x = -0.18 * Math.sin(p * Math.PI);
          actor.rotation.y = Math.sin(p * Math.PI) * 0.22;
          ringMat.opacity = Math.max(0, 0.8 * (1 - p));
          this.asset.portalRing.scale.setScalar(1.1 + 0.7 * p);
        } else if (t < 2.2) {
          const p = (t - 1.65) / 0.55;
          const squash = Math.sin(p * Math.PI) * 0.14;
          actor.position.set(0, 0, 0.18);
          actor.scale.set(1 + squash, 1 - squash, 1 + squash);
          actor.rotation.set(0, 0, 0);
          ringMat.opacity = 0;
        } else {
          this.play('idle');
          return;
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
          return;
        }
        break;
      }

      case 'idle': {
        if (this.morphology === 'floating') {
          actor.position.y = 0.12 + Math.sin(t * 2.2) * 0.06;
          actor.rotation.z = Math.sin(t * 1.4) * 0.05;
        } else if (this.morphology === 'winged') {
          actor.position.y = 0.04 + Math.abs(Math.sin(t * 3.2)) * 0.05;
          actor.scale.x = 1 + Math.sin(t * 6.4) * 0.025;
        } else if (this.morphology === 'tentacle') {
          actor.rotation.z = Math.sin(t * 2.0) * 0.05;
          actor.scale.y = 1 + Math.sin(t * 2.5) * 0.03;
        } else {
          actor.scale.y = 1 + Math.sin(t * 2.6) * 0.022;
          actor.scale.x = 1 - Math.sin(t * 2.6) * 0.01;
          actor.rotation.y = Math.sin(t * 1.1) * 0.05;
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
        actor.position.y = Math.abs(Math.sin(t * speed * 2)) * 0.05;
        if (Math.abs(dx) + Math.abs(dz) > 0.0001) {
          actor.rotation.y = Math.atan2(dx, dz) * 0.32;
        }
        actor.rotation.z = Math.sin(t * speed * 2) * 0.04;
        break;
      }

      case 'dance': {
        const beat = t * 5.2;
        actor.position.y = Math.abs(Math.sin(beat)) * 0.13;
        actor.position.x = Math.sin(beat * 0.5) * 0.11;
        actor.rotation.y = Math.sin(beat * 0.5) * 0.38;
        actor.rotation.z = Math.cos(beat) * 0.08;
        const pulse = Math.sin(beat * 2) * 0.04;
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
        actor.rotation.z = Math.sin(t * 4.5) * 0.05;
        actor.rotation.y = Math.sin(t * 2.5) * 0.14;
        actor.position.y = Math.abs(Math.sin(t * 3.75)) * 0.03;
        break;
      }
    }

    this.updateArticulatedJoints(t);
  }
}
