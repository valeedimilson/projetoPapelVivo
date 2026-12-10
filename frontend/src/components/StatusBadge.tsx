import React from 'react';
import type { JobState } from '../types/api';

const STATE_CONFIG: Record<JobState, { label: string; className: string }> = {
  UPLOADED: { label: 'Imagem recebida', className: 'status-processing' },
  PROCESSING_IMAGE: { label: 'Pré-processamento', className: 'status-processing' },
  SEGMENTING: { label: 'Segmentando desenho', className: 'status-processing' },
  WAITING_FOR_MODEL: { label: 'Aguardando modelo 3D', className: 'status-waiting' },
  VALIDATING_MODEL: { label: 'Validando modelo 3D', className: 'status-processing' },
  OPTIMIZING: { label: 'Otimizando p/ celular', className: 'status-processing' },
  GENERATING_TARGET: { label: 'Preparando alvo AR', className: 'status-waiting' },
  READY: { label: 'Pronto para AR', className: 'status-ready' },
  FAILED: { label: 'Erro no processamento', className: 'status-failed' },
};

export const StatusBadge: React.FC<{ state: JobState }> = ({ state }) => {
  const cfg = STATE_CONFIG[state] || { label: state, className: 'status-processing' };
  return <span className={`status-badge ${cfg.className}`}>{cfg.label}</span>;
};
