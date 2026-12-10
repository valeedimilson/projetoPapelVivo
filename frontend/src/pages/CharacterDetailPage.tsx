import React, { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { Camera, CheckCircle2, Cpu, Layers, Play, Printer, Sliders, Sparkles } from 'lucide-react';
import { apiClient } from '../services/apiClient';
import type { AnimationCode, CharacterOut } from '../types/api';
import { StatusBadge } from '../components/StatusBadge';
import { Character3DViewer } from '../features/characters/Character3DViewer';
import { SegmentationStudioModal } from '../features/drawings/SegmentationStudioModal';
import { compileAndUploadMindARTarget } from '../features/augmented-reality/mindarCompiler';

export const CharacterDetailPage: React.FC = () => {
  const { characterId } = useParams<{ characterId: string }>();
  const [character, setCharacter] = useState<CharacterOut | null>(null);
  const [selectedAnim, setSelectedAnim] = useState<AnimationCode>('idle');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [compilingTarget, setCompilingTarget] = useState(false);
  const [compileProgress, setCompileProgress] = useState(0);
  const [studioOpen, setStudioOpen] = useState(false);

  const fetchCharacter = async () => {
    if (!characterId) return;
    try {
      const data = await apiClient.getCharacter(characterId);
      setCharacter(data);
      const enabled = data.animations.filter((a) => a.is_enabled);
      if (enabled.length > 0 && !enabled.some((a) => a.code === selectedAnim)) {
        setSelectedAnim(enabled[0].code);
      }
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Personagem não encontrado.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchCharacter();
  }, [characterId]);

  const handleCompileMindAR = async () => {
    if (!character) return;
    setCompilingTarget(true);
    setCompileProgress(0);
    setError(null);
    try {
      const refUrl = character.drawing.corrected_url || character.drawing.original_url;
      await compileAndUploadMindARTarget({
        characterId: character.id,
        referenceImageUrl: refUrl,
        onProgress: (pct) => setCompileProgress(pct),
      });
      await fetchCharacter();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha ao compilar alvo MindAR.');
    } finally {
      setCompilingTarget(false);
    }
  };

  if (loading) {
    return <div className="card">Carregando personagem...</div>;
  }

  if (error || !character) {
    return <div className="alert-box alert-error">{error || 'Personagem não encontrado.'}</div>;
  }

  const enabledAnimations = character.animations.filter((a) => a.is_enabled);
  const effectiveRenderMode =
    character.render_mode === '3d_glb' && character.active_model ? '3d_glb' : '2.5d_fallback';
  const glbUrl = character.active_model
    ? character.active_model.optimized_glb_url || character.active_model.glb_url
    : null;
  const segmentedTextureUrl =
    character.drawing.segmented_url || character.drawing.corrected_url || character.drawing.original_url;
  const paperReferenceUrl = character.drawing.corrected_url || character.drawing.original_url;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.35rem' }}>
      <div className="section-header no-print">
        <div>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.65rem', flexWrap: 'wrap' }}>
            <h1 className="section-title">{character.name}</h1>
            <StatusBadge state={character.status} />
          </div>
          <p className="muted" style={{ margin: '0.25rem 0 0' }}>
            {character.drawing.author_nickname ? `Criado por ${character.drawing.author_nickname} • ` : ''}
            Morfologia: <strong>{character.morphology_profile}</strong> • Renderização:{' '}
            <strong>{effectiveRenderMode === '3d_glb' ? 'Modelo 3D GLB' : 'Híbrido 2.5D Fiel ao Desenho'}</strong>
          </p>
        </div>

        <div style={{ display: 'flex', gap: '0.65rem', flexWrap: 'wrap' }}>
          <button type="button" className="btn btn-secondary" onClick={() => setStudioOpen(true)}>
            <Sliders size={17} />
            Estúdio de Recorte & Partes 2.5D
          </button>
          <button type="button" className="btn btn-secondary" onClick={() => window.print()}>
            <Printer size={17} />
            Imprimir Folha Alvo
          </button>
          <Link to={`/ar/${character.id}`} className="btn btn-emerald">
            <Camera size={19} />
            Abrir Realidade Aumentada
          </Link>
        </div>
      </div>

      <div className="grid-2 no-print">
        <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.5rem' }}>
            <h3 style={{ margin: 0 }}>Pré-visualização Tridimensional</h3>
            <button
              type="button"
              className="btn btn-accent btn-sm"
              onClick={() => setSelectedAnim('jump_out')}
            >
              <Sparkles size={15} />
              Testar Salto do Papel
            </button>
          </div>

          <Character3DViewer
            renderMode={effectiveRenderMode}
            glbUrl={glbUrl}
            segmentedTextureUrl={segmentedTextureUrl}
            articulatedParts={character.drawing.articulated_parts}
            paperReferenceUrl={paperReferenceUrl}
            morphologyProfile={character.morphology_profile}
            animations={enabledAnimations}
            selectedAnimation={selectedAnim}
            onAnimationChange={(code) => setSelectedAnim(code)}
          />

          {character.active_model?.validation_report.visual_preservation?.recommend_2_5d_fallback &&
            character.render_mode === '3d_glb' && (
              <div className="alert-box alert-info" style={{ margin: 0 }}>
                <strong>Aviso de Preservação Visual:</strong>{' '}
                {character.active_model.validation_report.visual_preservation.explanation}{' '}
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  style={{ marginTop: '0.45rem' }}
                  onClick={async () => {
                    await apiClient.activate25DFallback(character.id);
                    await fetchCharacter();
                  }}
                >
                  <Layers size={14} /> Ativar Marionete 2.5D Articulada Fiel
                </button>
              </div>
            )}

          <div>
            <div style={{ fontWeight: 700, fontSize: '0.9rem', marginBottom: '0.5rem' }}>
              Animações compatíveis disponíveis ({enabledAnimations.length}):
            </div>
            <div className="anim-chips">
              {enabledAnimations.map((anim) => (
                <button
                  key={anim.id}
                  type="button"
                  className={`anim-chip ${selectedAnim === anim.code ? 'active' : ''}`}
                  onClick={() => setSelectedAnim(anim.code)}
                >
                  <Play size={13} />
                  {anim.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.15rem' }}>
          <div className="card">
            <h3 style={{ marginTop: 0 }}>Desenho Original da Folha</h3>
            <div
              style={{
                background: '#f8fafc',
                borderRadius: '12px',
                border: '1px solid #e2e8f0',
                padding: '0.75rem',
                display: 'flex',
                justifyContent: 'center',
              }}
            >
              <img
                src={paperReferenceUrl}
                alt={`Desenho original de ${character.name}`}
                style={{ maxWidth: '100%', maxHeight: '280px', objectFit: 'contain', borderRadius: '8px' }}
              />
            </div>
            <p className="muted" style={{ fontSize: '0.86rem', marginBottom: 0 }}>
              Aponte a câmera no modo AR para esta folha impressa (ou exibida em outra tela sem reflexo)
              para ver o personagem saltar para fora do papel.
            </p>
          </div>

          <div className="card">
            <h3 style={{ marginTop: 0 }}>Status do Reconhecimento AR (MindAR)</h3>
            {character.has_mindar_target ? (
              <div className="alert-box alert-success" style={{ marginBottom: '0.75rem' }}>
                <CheckCircle2 size={17} style={{ verticalAlign: 'middle', marginRight: '6px' }} />
                Arquivo de rastreamento <code>.mind</code> pronto e vinculado a este desenho!
              </div>
            ) : (
              <div className="alert-box alert-info" style={{ marginBottom: '0.75rem' }}>
                O alvo <code>.mind</code> será compilado automaticamente ao abrir a câmera AR, ou você pode
                prepará-lo agora mesmo com 1 clique:
              </div>
            )}

            <button
              type="button"
              className="btn btn-secondary btn-sm"
              disabled={compilingTarget}
              onClick={handleCompileMindAR}
            >
              <Cpu size={16} />
              {compilingTarget
                ? `Compilando pontos da folha (${compileProgress}%)...`
                : character.has_mindar_target
                ? 'Recompilar Alvo MindAR (.mind)'
                : 'Gerar Alvo MindAR (.mind) Agora'}
            </button>

            {character.active_model && (
              <div style={{ marginTop: '1rem', fontSize: '0.84rem' }} className="muted">
                <strong>Modelo 3D vinculado:</strong> {character.active_model.validation_report.vertex_count ?? 0}{' '}
                vértices • {character.active_model.validation_report.face_count ?? 0} faces • Provedor:{' '}
                <code>{character.active_model.provider}</code>
              </div>
            )}

            {!character.active_model && (
              <div style={{ marginTop: '0.85rem', fontSize: '0.84rem' }} className="muted">
                Exibindo <strong>Marionete 2.5D Articulada</strong> ({character.drawing.articulated_parts.length}{' '}
                partes móveis) preservando 100% do desenho original. Você pode ajustar pivôs e perspectiva em{' '}
                <button
                  type="button"
                  onClick={() => setStudioOpen(true)}
                  style={{
                    background: 'none',
                    border: 'none',
                    padding: 0,
                    color: '#2563eb',
                    fontWeight: 700,
                    cursor: 'pointer',
                  }}
                >
                  Estúdio de Recorte & Partes 2.5D
                </button>{' '}
                ou importar um <code>.glb</code> no{' '}
                <Link to="/admin" style={{ color: '#2563eb', fontWeight: 700 }}>
                  Painel Administrativo
                </Link>
                .
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Área limpa dedicada para impressão da folha alvo quando o usuário clica em "Imprimir Folha Alvo" */}
      <div style={{ display: 'none' }} className="print-only-sheet">
        <h2>{character.name} — Folha Alvo Desenho Vivo AR</h2>
        <img src={paperReferenceUrl} alt={character.name} style={{ maxWidth: '100%' }} />
      </div>

      {studioOpen && (
        <SegmentationStudioModal
          character={character}
          onUpdated={fetchCharacter}
          onClose={() => setStudioOpen(false)}
        />
      )}
    </div>
  );
};
