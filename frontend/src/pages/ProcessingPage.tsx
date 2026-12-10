import React from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowRight, Eye, ShieldCheck } from 'lucide-react';
import { useJobProgress } from '../hooks/useJobProgress';
import { DrawingStepsTimeline } from '../features/drawings/DrawingStepsTimeline';
import { StatusBadge } from '../components/StatusBadge';

export const ProcessingPage: React.FC = () => {
  const { jobId } = useParams<{ jobId: string }>();
  const { job, loading, error } = useJobProgress(jobId);

  if (loading && !job) {
    return <div className="card">Consultando estado real do processamento no servidor...</div>;
  }

  if (error || !job) {
    return (
      <div className="alert-box alert-error">
        {error || 'Tarefa de processamento não encontrada.'}
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.35rem' }}>
      <div className="section-header">
        <div>
          <h1 className="section-title">Andamento do Processamento</h1>
          <p className="muted" style={{ margin: '0.25rem 0 0' }}>
            Status sincronizado em tempo real com o servidor (Tarefa #{job.id.slice(0, 8)}).
          </p>
        </div>
        <StatusBadge state={job.state} />
      </div>

      {job.error_message && (
        <div className="alert-box alert-error">
          <strong>Erro reportado pelo worker:</strong> {job.error_message}
        </div>
      )}

      <div className="grid-2">
        <div className="card">
          <h3 style={{ marginTop: 0 }}>Etapas Reais do Pipeline</h3>
          <DrawingStepsTimeline currentState={job.state} />
        </div>

        <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          <h3 style={{ margin: 0 }}>Detalhe Atual</h3>
          <div className="alert-box alert-info" style={{ margin: 0 }}>
            {job.current_step_detail}
          </div>

          {job.state === 'WAITING_FOR_MODEL' && (
            <div className="alert-box alert-success" style={{ margin: 0 }}>
              <strong>Imagem pronta!</strong> O desenho já pode ser visualizado em modo híbrido 2.5D
              imediatamente, ou o professor/administrador pode importar o arquivo <code>.glb</code> gerado
              gratuitamente no Tripo Studio / Meshy através do Painel Administrativo.
            </div>
          )}

          <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
            {job.character_id && (
              <Link to={`/personagens/${job.character_id}`} className="btn btn-primary">
                <Eye size={18} />
                Abrir Página do Personagem
                <ArrowRight size={16} />
              </Link>
            )}
            <Link to="/admin" className="btn btn-secondary">
              <ShieldCheck size={18} />
              Importar GLB no Admin
            </Link>
          </div>

          <div>
            <h4 style={{ marginBottom: '0.5rem' }}>Registro Técnico de Eventos</h4>
            <div
              style={{
                background: '#0f172a',
                color: '#e2e8f0',
                borderRadius: '12px',
                padding: '0.85rem',
                fontSize: '0.82rem',
                fontFamily: 'monospace',
                maxHeight: '220px',
                overflowY: 'auto',
              }}
            >
              {job.logs.map((entry, idx) => (
                <div key={idx} style={{ marginBottom: '0.4rem' }}>
                  <span style={{ color: '#60a5fa' }}>
                    [{new Date(entry.timestamp).toLocaleTimeString()}]
                  </span>{' '}
                  <strong style={{ color: '#34d399' }}>{entry.state}</strong>: {entry.detail}
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
