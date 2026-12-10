import React, { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, CheckCircle2, Play, RotateCcw, ScanLine } from 'lucide-react';
import { apiClient } from '../services/apiClient';
import type { ARTargetOut, AnimationCode } from '../types/api';
import { compileAndUploadMindARTarget } from '../features/augmented-reality/mindarCompiler';
import { MindARCanvas } from '../features/augmented-reality/MindARCanvas';

export const ARViewPage: React.FC = () => {
  const { characterId } = useParams<{ characterId: string }>();
  const [targetData, setTargetData] = useState<ARTargetOut | null>(null);
  const [loadingStatus, setLoadingStatus] = useState<string>('Carregando dados do personagem...');
  const [compileProgress, setCompileProgress] = useState<number | null>(null);
  const [cameraReady, setCameraReady] = useState(false);
  const [isTracking, setIsTracking] = useState(false);
  const [activeAnim, setActiveAnim] = useState<AnimationCode>('jump_out');
  const [replayNonce, setReplayNonce] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!characterId) return;
    let cancelled = false;

    const prepareAR = async () => {
      try {
        setLoadingStatus('Consultando modelo 3D e alvo de reconhecimento da folha...');
        let arInfo = await apiClient.getARTarget(characterId);
        if (cancelled) return;

        // Caso o arquivo .mind ainda não tenha sido gerado, compila automaticamente a partir da folha original!
        if (!arInfo.has_target_file || !arInfo.mindar_target_url) {
          setLoadingStatus('Gerando mapa de reconhecimento MindAR (.mind) específico desta folha...');
          setCompileProgress(0);
          arInfo = await compileAndUploadMindARTarget({
            characterId,
            referenceImageUrl: arInfo.reference_image_url,
            onProgress: (pct) => {
              if (!cancelled) setCompileProgress(pct);
            },
          });
          setCompileProgress(null);
        }

        if (!cancelled) {
          setTargetData(arInfo);
          setLoadingStatus('Solicitando acesso à câmera e iniciando motor WebGL...');
        }
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Erro ao preparar experiência AR.');
        }
      }
    };

    prepareAR();

    return () => {
      cancelled = true;
    };
  }, [characterId]);

  return (
    <div className="ar-fullscreen">
      {targetData && targetData.mindar_target_url && !error && (
        <MindARCanvas
          targetData={targetData}
          activeAnimation={activeAnim}
          replayNonce={replayNonce}
          onTrackingChange={(tracked) => setIsTracking(tracked)}
          onAnimationAutoSwitch={(code) => setActiveAnim(code)}
          onReady={() => setCameraReady(true)}
          onError={(msg) => setError(msg)}
        />
      )}

      {/* Barra superior: voltar + indicador real de rastreamento */}
      <div className="ar-hud-top">
        <Link
          to={characterId ? `/personagens/${characterId}` : '/explorar'}
          className="btn btn-glass btn-sm"
        >
          <ArrowLeft size={16} />
          Sair do AR
        </Link>

        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '0.45rem',
            padding: '0.38rem 0.85rem',
            borderRadius: '999px',
            fontSize: '0.82rem',
            fontWeight: 700,
            background: isTracking ? 'rgba(22, 163, 74, 0.92)' : 'rgba(30, 41, 59, 0.85)',
            border: '1px solid rgba(255,255,255,0.25)',
          }}
        >
          {isTracking ? (
            <>
              <CheckCircle2 size={15} />
              <span>Folha reconhecida!</span>
            </>
          ) : (
            <>
              <ScanLine size={15} />
              <span>{cameraReady ? 'Aponte para o desenho...' : 'Iniciando câmera...'}</span>
            </>
          )}
        </div>
      </div>

      {/* Quadro guia central enquanto a folha ainda não está visível */}
      {cameraReady && !isTracking && !error && (
        <div className="ar-guide-frame">
          Enquadre a folha do desenho bem iluminada para o personagem saltar do papel
        </div>
      )}

      {/* Overlay de carregamento ou compilação inicial do target .mind */}
      {!cameraReady && !error && (
        <div
          style={{
            position: 'absolute',
            inset: 0,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '1.5rem',
            color: '#ffffff',
            textAlign: 'center',
            background: 'rgba(15, 23, 42, 0.88)',
            zIndex: 8,
          }}
        >
          <div style={{ fontWeight: 800, fontSize: '1.15rem', marginBottom: '0.5rem' }}>
            {loadingStatus}
          </div>
          {compileProgress !== null && (
            <div style={{ fontSize: '0.95rem', color: '#93c5fd' }}>
              Progresso real da compilação MindAR: {compileProgress}%
            </div>
          )}
        </div>
      )}

      {/* Tratamento transparente de erro de câmera/WebGL */}
      {error && (
        <div
          style={{
            position: 'absolute',
            inset: 0,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '1.5rem',
            zIndex: 12,
            background: 'rgba(15, 23, 42, 0.92)',
          }}
        >
          <div className="modal-card">
            <h3 style={{ marginTop: 0, color: '#b91c1c' }}>Não foi possível abrir a câmera AR</h3>
            <p className="muted" style={{ lineHeight: 1.5 }}>
              {error}
            </p>
            <p className="muted" style={{ fontSize: '0.85rem' }}>
              Verifique se você concedeu permissão à câmera no navegador e se está acessando via{' '}
              <code>https://</code> ou <code>localhost</code>.
            </p>
            <Link
              to={characterId ? `/personagens/${characterId}` : '/'}
              className="btn btn-primary"
            >
              Voltar ao Visualizador 3D
            </Link>
          </div>
        </div>
      )}

      {/* Controles inferiores de animação em AR */}
      {targetData && cameraReady && !error && (
        <div className="ar-hud-bottom">
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
            <strong style={{ fontSize: '0.95rem' }}>{targetData.character_name}</strong>
            <button
              type="button"
              className="btn btn-accent btn-sm"
              onClick={() => {
                setActiveAnim('jump_out');
                setReplayNonce((n) => n + 1);
              }}
            >
              <RotateCcw size={15} />
              Reiniciar Salto do Papel
            </button>
          </div>

          <div
            style={{
              display: 'flex',
              gap: '0.45rem',
              overflowX: 'auto',
              paddingBottom: '0.2rem',
            }}
          >
            {targetData.animations.map((anim) => (
              <button
                key={anim.id}
                type="button"
                onClick={() => setActiveAnim(anim.code)}
                className="btn btn-sm"
                style={{
                  whiteSpace: 'nowrap',
                  background:
                    activeAnim === anim.code ? '#2563eb' : 'rgba(255, 255, 255, 0.16)',
                  color: '#ffffff',
                  border: '1px solid rgba(255,255,255,0.28)',
                }}
              >
                <Play size={13} />
                {anim.label}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
