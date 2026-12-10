import * as THREE from 'three';

export interface ExtrudeCutoutOptions {
  width: number;
  height: number;
  pivotOffsetX: number;
  pivotOffsetY: number;
  depth?: number;
  maxGridResolution?: number;
}

/**
 * Converte uma textura RGBA recortada do desenho do aluno em uma ÚNICA malha 3D sólida,
 * fechada (watertight) e contínua com paredes laterais suaves:
 * - Elimina completamente o efeito de "imagem triplicada / folhas separadas" ao olhar de lado.
 * - Aplica leve dilatação de silhueta + fundo papel-cartão interno aos traços finos (como
 *   pernas e braços de bonecos palito) para formar uma miniatura 3D recortada firme (estilo standee/Paper Mario).
 * - Suaviza os vértices de borda (Laplacian contour smoothing) para laterais orgânicas sem serrilhado.
 */
export function buildSolidExtrudedCutoutMesh(
  sourceTexture: THREE.Texture,
  options: ExtrudeCutoutOptions
): THREE.Mesh | null {
  const img = sourceTexture.image as
    | HTMLImageElement
    | HTMLCanvasElement
    | ImageBitmap
    | undefined;
  if (!img || !img.width || !img.height) {
    return null;
  }

  const maxGrid = options.maxGridResolution ?? 128;
  const depth = options.depth ?? 0.022;
  const halfDepth = depth / 2;

  // 1. Prepara textura composta sobre papel-cartão claro APENAS dentro da silhueta do recorte,
  // evitando que traços finos de caneta fiquem sem corpo e garantindo nitidez total na frente e no verso.
  const texW = Math.min(1024, img.width);
  const texH = Math.min(1024, img.height);
  const hiCanvas = document.createElement('canvas');
  hiCanvas.width = texW;
  hiCanvas.height = texH;
  const hiCtx = hiCanvas.getContext('2d', { willReadFrequently: true });
  if (!hiCtx) return null;

  hiCtx.clearRect(0, 0, texW, texH);
  hiCtx.drawImage(img, 0, 0, texW, texH);

  // 2. Amostra grade binária da silhueta com 1 célula de margem vazia garantida ao redor
  const scale = maxGrid / Math.max(img.width, img.height);
  const innerW = Math.max(24, Math.round(img.width * scale));
  const innerH = Math.max(24, Math.round(img.height * scale));
  const gridW = innerW + 2;
  const gridH = innerH + 2;

  const gridCanvas = document.createElement('canvas');
  gridCanvas.width = innerW;
  gridCanvas.height = innerH;
  const gridCtx = gridCanvas.getContext('2d', { willReadFrequently: true });
  if (!gridCtx) return null;

  gridCtx.clearRect(0, 0, innerW, innerH);
  gridCtx.drawImage(img, 0, 0, innerW, innerH);
  const rgba = gridCtx.getImageData(0, 0, innerW, innerH).data;

  const rawMask = new Uint8Array(gridW * gridH);
  let activeCount = 0;
  for (let y = 0; y < innerH; y++) {
    for (let x = 0; x < innerW; x++) {
      const alpha = rgba[(y * innerW + x) * 4 + 3];
      if (alpha >= 42) {
        rawMask[(y + 1) * gridW + (x + 1)] = 1;
        activeCount++;
      }
    }
  }

  if (activeCount === 0) {
    return null;
  }

  // Dilatação leve de 1 célula (vizinhança 4-conexa) para dar corpo contínuo a traços finos de caneta
  const mask = new Uint8Array(gridW * gridH);
  for (let cy = 1; cy < gridH - 1; cy++) {
    for (let cx = 1; cx < gridW - 1; cx++) {
      const idx = cy * gridW + cx;
      if (
        rawMask[idx] ||
        rawMask[idx - 1] ||
        rawMask[idx + 1] ||
        rawMask[idx - gridW] ||
        rawMask[idx + gridW]
      ) {
        mask[idx] = 1;
      }
    }
  }

  // Preenche fundo branco-papel suave por trás dos pixels opacos na textura de alta resolução
  // para que a borda dilatada de 1 célula pareça papel recortado real e não transparente
  const backedCanvas = document.createElement('canvas');
  backedCanvas.width = texW;
  backedCanvas.height = texH;
  const backedCtx = backedCanvas.getContext('2d');
  if (backedCtx) {
    backedCtx.fillStyle = '#f8fafc';
    backedCtx.fillRect(0, 0, texW, texH);
    backedCtx.drawImage(hiCanvas, 0, 0);
  }
  const bakedTexture = new THREE.CanvasTexture(backedCtx ? backedCanvas : hiCanvas);
  bakedTexture.colorSpace = THREE.SRGBColorSpace;
  bakedTexture.needsUpdate = true;

  // 3. Constrói grade de vértices 2D compartilhada (garante malha 100% fechada sem frestas!)
  const vCols = gridW + 1;
  const vRows = gridH + 1;
  const vx = new Float32Array(vCols * vRows);
  const vy = new Float32Array(vCols * vRows);

  // Mapeia células internas [1 .. innerW+1] -> U [0 .. 1] e [1 .. innerH+1] -> V [0 .. 1]
  for (let gy = 0; gy < vRows; gy++) {
    const normV = (gy - 1) / innerH; // 0 no topo, 1 na base
    for (let gx = 0; gx < vCols; gx++) {
      const normU = (gx - 1) / innerW; // 0 na esquerda, 1 na direita
      const vIdx = gy * vCols + gx;
      vx[vIdx] = normU;
      vy[vIdx] = normV;
    }
  }

  // Identifica arestas de contorno externas/internas e suaviza os vértices de silhueta (2 passadas Laplacianas)
  const boundaryNeighbors: Map<number, number[]> = new Map();
  const addBoundaryEdge = (vA: number, vB: number) => {
    let listA = boundaryNeighbors.get(vA);
    if (!listA) {
      listA = [];
      boundaryNeighbors.set(vA, listA);
    }
    listA.push(vB);

    let listB = boundaryNeighbors.get(vB);
    if (!listB) {
      listB = [];
      boundaryNeighbors.set(vB, listB);
    }
    listB.push(vA);
  };

  const isCellFilled = (cx: number, cy: number): boolean => {
    if (cx < 0 || cx >= gridW || cy < 0 || cy >= gridH) return false;
    return mask[cy * gridW + cx] === 1;
  };

  interface BoundarySegment {
    v0: number;
    v1: number;
    nx: number;
    ny: number;
  }
  const wallSegments: BoundarySegment[] = [];

  for (let cy = 0; cy < gridH; cy++) {
    for (let cx = 0; cx < gridW; cx++) {
      if (!isCellFilled(cx, cy)) continue;

      const tl = cy * vCols + cx;
      const tr = cy * vCols + (cx + 1);
      const bl = (cy + 1) * vCols + cx;
      const br = (cy + 1) * vCols + (cx + 1);

      // Topo (cy - 1 vazio -> normal +Y no mundo 3D, pois gy cresce para baixo)
      if (!isCellFilled(cx, cy - 1)) {
        wallSegments.push({ v0: tr, v1: tl, nx: 0, ny: 1 });
        addBoundaryEdge(tr, tl);
      }
      // Base (cy + 1 vazio -> normal -Y no mundo 3D)
      if (!isCellFilled(cx, cy + 1)) {
        wallSegments.push({ v0: bl, v1: br, nx: 0, ny: -1 });
        addBoundaryEdge(bl, br);
      }
      // Esquerda (cx - 1 vazio -> normal -X)
      if (!isCellFilled(cx - 1, cy)) {
        wallSegments.push({ v0: tl, v1: bl, nx: -1, ny: 0 });
        addBoundaryEdge(tl, bl);
      }
      // Direita (cx + 1 vazio -> normal +X)
      if (!isCellFilled(cx + 1, cy)) {
        wallSegments.push({ v0: br, v1: tr, nx: 1, ny: 0 });
        addBoundaryEdge(br, tr);
      }
    }
  }

  // Suavização Laplaciana conservadora dos vértices de contorno (remove aspecto serrilhado de pixel)
  for (let iter = 0; iter < 2; iter++) {
    const nextVx = new Float32Array(vx);
    const nextVy = new Float32Array(vy);
    for (const [vIdx, neighbors] of boundaryNeighbors.entries()) {
      if (neighbors.length < 2) continue;
      let sumX = 0;
      let sumY = 0;
      for (const nIdx of neighbors) {
        sumX += vx[nIdx];
        sumY += vy[nIdx];
      }
      const avgX = sumX / neighbors.length;
      const avgY = sumY / neighbors.length;
      nextVx[vIdx] = vx[vIdx] * 0.62 + avgX * 0.38;
      nextVy[vIdx] = vy[vIdx] * 0.62 + avgY * 0.38;
    }
    vx.set(nextVx);
    vy.set(nextVy);
  }

  // 4. Monta buffers de geometria com 2 grupos de material:
  //    Grupo 0 = Frente e Verso texturizados com o desenho original
  //    Grupo 1 = Parede lateral sólida contínua (cor de borda de papel-cartão, zero imagem repetida!)
  const positions: number[] = [];
  const normals: number[] = [];
  const uvs: number[] = [];

  const toWorldX = (u: number) => (u - 0.5) * options.width + options.pivotOffsetX;
  const toWorldY = (v: number) => (1.0 - v) * options.height + options.pivotOffsetY;
  const clamp01 = (val: number) => (val < 0 ? 0 : val > 1 ? 1 : val);

  const pushVertex = (
    u: number,
    v: number,
    z: number,
    nx: number,
    ny: number,
    nz: number
  ) => {
    positions.push(toWorldX(u), toWorldY(v), z);
    normals.push(nx, ny, nz);
    uvs.push(clamp01(u), clamp01(1.0 - v));
  };

  // Grupo 0: Tampas Frontal (+halfDepth) e Traseira (-halfDepth)
  for (let cy = 0; cy < gridH; cy++) {
    for (let cx = 0; cx < gridW; cx++) {
      if (!isCellFilled(cx, cy)) continue;

      const tl = cy * vCols + cx;
      const tr = cy * vCols + (cx + 1);
      const bl = (cy + 1) * vCols + cx;
      const br = (cy + 1) * vCols + (cx + 1);

      const uTL = vx[tl], vTL = vy[tl];
      const uTR = vx[tr], vTR = vy[tr];
      const uBL = vx[bl], vBL = vy[bl];
      const uBR = vx[br], vBR = vy[br];

      // Frente (+Z, anti-horário no mundo XY onde Y cresce para cima)
      pushVertex(uBL, vBL, halfDepth, 0, 0, 1);
      pushVertex(uBR, vBR, halfDepth, 0, 0, 1);
      pushVertex(uTR, vTR, halfDepth, 0, 0, 1);

      pushVertex(uBL, vBL, halfDepth, 0, 0, 1);
      pushVertex(uTR, vTR, halfDepth, 0, 0, 1);
      pushVertex(uTL, vTL, halfDepth, 0, 0, 1);

      // Verso (-Z, winding invertido para face externa traseira correta)
      pushVertex(uBR, vBR, -halfDepth, 0, 0, -1);
      pushVertex(uBL, vBL, -halfDepth, 0, 0, -1);
      pushVertex(uTL, vTL, -halfDepth, 0, 0, -1);

      pushVertex(uBR, vBR, -halfDepth, 0, 0, -1);
      pushVertex(uTL, vTL, -halfDepth, 0, 0, -1);
      pushVertex(uTR, vTR, -halfDepth, 0, 0, -1);
    }
  }

  const capVertexCount = positions.length / 3;

  // Grupo 1: Paredes laterais contínuas fechando frente e verso
  for (const seg of wallSegments) {
    const u0 = vx[seg.v0], v0 = vy[seg.v0];
    const u1 = vx[seg.v1], v1 = vy[seg.v1];

    // Calcula normal lateral real a partir da tangente suavizada
    const dx = toWorldX(u1) - toWorldX(u0);
    const dy = toWorldY(v1) - toWorldY(v0);
    const len = Math.hypot(dx, dy);
    const nx = len > 1e-6 ? dy / len : seg.nx;
    const ny = len > 1e-6 ? -dx / len : seg.ny;

    pushVertex(u0, v0, halfDepth, nx, ny, 0);
    pushVertex(u1, v1, halfDepth, nx, ny, 0);
    pushVertex(u1, v1, -halfDepth, nx, ny, 0);

    pushVertex(u0, v0, halfDepth, nx, ny, 0);
    pushVertex(u1, v1, -halfDepth, nx, ny, 0);
    pushVertex(u0, v0, -halfDepth, nx, ny, 0);
  }

  const totalVertexCount = positions.length / 3;
  const sideVertexCount = totalVertexCount - capVertexCount;

  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geometry.setAttribute('normal', new THREE.Float32BufferAttribute(normals, 3));
  geometry.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));

  geometry.clearGroups();
  geometry.addGroup(0, capVertexCount, 0);
  if (sideVertexCount > 0) {
    geometry.addGroup(capVertexCount, sideVertexCount, 1);
  }

  const faceMaterial = new THREE.MeshStandardMaterial({
    map: bakedTexture,
    roughness: 0.75,
    metalness: 0.03,
  });

  // Borda lateral sólida estilo papel-cartão / acrílico fosco (sem repetir a textura na lateral!)
  const sideEdgeMaterial = new THREE.MeshStandardMaterial({
    color: 0xdbe4ef,
    roughness: 0.85,
    metalness: 0.02,
  });

  const mesh = new THREE.Mesh(geometry, [faceMaterial, sideEdgeMaterial]);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  return mesh;
}
