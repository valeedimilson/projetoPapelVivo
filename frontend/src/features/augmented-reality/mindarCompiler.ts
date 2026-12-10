import { Compiler } from 'mind-ar/dist/mindar-image.prod.js';
import { apiClient } from '../../services/apiClient';
import type { ARTargetOut } from '../../types/api';

function loadImageElement(src: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error('Falha ao carregar imagem de referência para compilação MindAR.'));
    img.src = src;
  });
}

/**
 * Compila a imagem original/corrigida da folha em um arquivo binário real `.mind`
 * utilizando o compilador oficial do MindAR no navegador e persiste no backend.
 */
export async function compileAndUploadMindARTarget(params: {
  characterId: string;
  referenceImageUrl: string;
  onProgress?: (percent: number) => void;
}): Promise<ARTargetOut> {
  const imageEl = await loadImageElement(params.referenceImageUrl);
  const compiler = new Compiler();

  await compiler.compileImageTargets([imageEl], (progress: number) => {
    params.onProgress?.(Math.round(progress));
  });

  const exportedBuffer = compiler.exportData();
  const blob = new Blob([exportedBuffer], { type: 'application/octet-stream' });
  return apiClient.uploadARTarget(params.characterId, blob, `${params.characterId}.mind`);
}
