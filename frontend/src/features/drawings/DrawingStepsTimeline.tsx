import React from 'react';
import { AlertCircle, CheckCircle2, Clock, Loader2 } from 'lucide-react';
import type { JobState } from '../../types/api';

interface StepItem {
  key: JobState;
  title: string;
  description: string;
}

const PIPELINE_STEPS: StepItem[] = [
  {
    key: 'UPLOADED',
    title: '1. Imagem recebida',
    description: 'Validação de formato, dimensões mínimas e nitidez da fotografia.',
  },
  {
    key: 'PROCESSING_IMAGE',
    title: '2. Pré-processamento',
    description: 'Correção de perspectiva da folha, redução de ruído e ajuste de iluminação.',
  },
  {
    key: 'SEGMENTING',
    title: '3. Segmentação e remoção de fundo',
    description: 'Separação do personagem do papel preservando cores e traços originais.',
  },
  {
    key: 'WAITING_FOR_MODEL',
    title: '4. Aguardando modelo 3D',
    description: 'Importação do modelo GLB gratuito (Tripo/Meshy) ou geração híbrida 2.5D fiel.',
  },
  {
    key: 'VALIDATING_MODEL',
    title: '5. Validação e otimização do modelo',
    description: 'Verificação de malha, texturas, esqueleto, animações e escala para celular.',
  },
  {
    key: 'GENERATING_TARGET',
    title: '6. Preparação para Realidade Aumentada',
    description: 'Compilação do arquivo de reconhecimento MindAR (.mind) específico da folha.',
  },
];

const STATE_ORDER: Record<JobState, number> = {
  UPLOADED: 0,
  PROCESSING_IMAGE: 1,
  SEGMENTING: 2,
  WAITING_FOR_MODEL: 3,
  VALIDATING_MODEL: 4,
  OPTIMIZING: 4,
  GENERATING_TARGET: 5,
  READY: 6,
  FAILED: -1,
};

export const DrawingStepsTimeline: React.FC<{ currentState: JobState }> = ({ currentState }) => {
  const currentRank = STATE_ORDER[currentState] ?? 0;

  return (
    <ul className="timeline-list">
      {PIPELINE_STEPS.map((step, index) => {
        const isDone = currentState === 'READY' || (currentRank > index && currentState !== 'FAILED');
        const isCurrent = currentRank === index && currentState !== 'READY' && currentState !== 'FAILED';

        return (
          <li
            key={step.key}
            className={`timeline-item ${isDone ? 'done' : ''} ${isCurrent ? 'current' : ''}`}
          >
            <div style={{ marginTop: '2px' }}>
              {isDone ? (
                <CheckCircle2 size={22} color="#16a34a" />
              ) : isCurrent ? (
                <Loader2 size={22} color="#2563eb" />
              ) : currentState === 'FAILED' && index === 0 ? (
                <AlertCircle size={22} color="#dc2626" />
              ) : (
                <Clock size={22} color="#94a3b8" />
              )}
            </div>
            <div>
              <div style={{ fontWeight: 700, fontSize: '0.96rem' }}>{step.title}</div>
              <div className="muted" style={{ fontSize: '0.86rem', marginTop: '0.15rem' }}>
                {step.description}
              </div>
            </div>
          </li>
        );
      })}
    </ul>
  );
};
