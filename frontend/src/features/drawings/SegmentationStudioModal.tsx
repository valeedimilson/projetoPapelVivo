import React, { useState } from 'react';
import { Check, Crop, Download, Layers, Plus, RotateCcw, Trash2, X } from 'lucide-react';
import { apiClient } from '../../services/apiClient';
import type { ArticulatedPartSpec, CharacterOut, MorphologyProfile } from '../../types/api';

interface SegmentationStudioModalProps {
  character: CharacterOut;
  onUpdated: () => Promise<void> | void;
  onClose: () => void;
}

const PART_LABEL_OPTIONS: { value: string; label: string; defaultLayer: number }[] = [
  { value: 'head', label: 'Cabeça', defaultLayer: 2 },
  { value: 'body', label: 'Corpo / Tronco', defaultLayer: 0 },
  { value: 'left_arm', label: 'Braço Esquerdo', defaultLayer: 3 },
  { value: 'right_arm', label: 'Braço Direito', defaultLayer: 3 },
  { value: 'left_leg', label: 'Perna Esquerda', defaultLayer: 1 },
  { value: 'right_leg', label: 'Perna Direita', defaultLayer: 1 },
  { value: 'wings', label: 'Asas', defaultLayer: -1 },
  { value: 'eyes', label: 'Olhos (Piscar)', defaultLayer: 3 },
  { value: 'tail', label: 'Cauda', defaultLayer: -1 },
  { value: 'tentacles', label: 'Tentáculos', defaultLayer: 1 },
  { value: 'custom_structure', label: 'Outra Estrutura', defaultLayer: 2 },
];

const PART_COLORS = [
  '#2563eb',
  '#16a34a',
  '#ea580c',
  '#9333ea',
  '#db2777',
  '#0891b2',
  '#ca8a04',
  '#dc2626',
];

const CORNER_NAMES = [
  '1. Topo Esquerdo',
  '2. Topo Direito',
  '3. Base Direita',
  '4. Base Esquerda',
];

export const SegmentationStudioModal: React.FC<SegmentationStudioModalProps> = ({
  character,
  onUpdated,
  onClose,
}) => {
  const drawing = character.drawing;
  const meta = drawing.segmentation_metadata || {};

  const initialCorners: number[][] = Array.isArray(meta.perspective_corners_norm) &&
    meta.perspective_corners_norm.length === 4
    ? (meta.perspective_corners_norm as number[][])
    : [
        [0.0, 0.0],
        [1.0, 0.0],
        [1.0, 1.0],
        [0.0, 1.0],
      ];

  const [tab, setTab] = useState<'parts' | 'perspective' | 'ready3d'>('parts');
  const [morphology, setMorphology] = useState<MorphologyProfile>(character.morphology_profile);
  const [bgSensitivity, setBgSensitivity] = useState<number>(
    typeof meta.bg_sensitivity === 'number' ? meta.bg_sensitivity : 24
  );

  const [parts, setParts] = useState<ArticulatedPartSpec[]>(() =>
    drawing.articulated_parts.map((p) => ({
      part_id: p.part_id,
      semantic_label: p.semantic_label,
      display_name: p.display_name,
      side: p.side,
      bbox_norm: [...p.bbox_norm],
      pivot_norm: [...p.pivot_norm],
      z_layer: p.z_layer,
    }))
  );
  const [selectedPartIdx, setSelectedPartIdx] = useState<number>(0);
  const [useAutoPartsOnSave, setUseAutoPartsOnSave] = useState<boolean>(false);

  const [corners, setCorners] = useState<number[][]>(initialCorners);
  const [activeCornerIdx, setActiveCornerIdx] = useState<number>(0);
  const [customPerspectiveTouched, setCustomPerspectiveTouched] = useState<boolean>(false);

  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const selectedPart = parts[selectedPartIdx] || null;

  const handleCanvasClickForPivot = (ev: React.MouseEvent<HTMLDivElement>) => {
    if (!selectedPart) return;
    const rect = ev.currentTarget.getBoundingClientRect();
    const nx = Math.max(0, Math.min(1, (ev.clientX - rect.left) / Math.max(rect.width, 1)));
    const ny = Math.max(0, Math.min(1, (ev.clientY - rect.top) / Math.max(rect.height, 1)));

    setUseAutoPartsOnSave(false);
    setParts((prev) =>
      prev.map((item, idx) =>
        idx === selectedPartIdx
          ? { ...item, pivot_norm: [Number(nx.toFixed(4)), Number(ny.toFixed(4))] }
          : item
      )
    );
  };

  const handleCanvasClickForCorner = (ev: React.MouseEvent<HTMLDivElement>) => {
    const rect = ev.currentTarget.getBoundingClientRect();
    const nx = Math.max(0, Math.min(1, (ev.clientX - rect.left) / Math.max(rect.width, 1)));
    const ny = Math.max(0, Math.min(1, (ev.clientY - rect.top) / Math.max(rect.height, 1)));

    setCustomPerspectiveTouched(true);
    setCorners((prev) =>
      prev.map((pt, idx) => (idx === activeCornerIdx ? [Number(nx.toFixed(4)), Number(ny.toFixed(4))] : pt))
    );
    setActiveCornerIdx((prev) => (prev + 1) % 4);
  };

  const updateSelectedPartBbox = (axisIdx: number, val: number) => {
    setUseAutoPartsOnSave(false);
    setParts((prev) =>
      prev.map((item, idx) => {
        if (idx !== selectedPartIdx) return item;
        const nextBox = [...item.bbox_norm];
        nextBox[axisIdx] = Number(val.toFixed(3));
        return { ...item, bbox_norm: nextBox };
      })
    );
  };

  const handleAddPart = () => {
    setUseAutoPartsOnSave(false);
    const newId = `part_${Date.now().toString().slice(-4)}`;
    const newPart: ArticulatedPartSpec = {
      part_id: newId,
      semantic_label: 'custom_structure',
      display_name: 'Nova Parte',
      side: null,
      bbox_norm: [0.3, 0.25, 0.4, 0.35],
      pivot_norm: [0.5, 0.42],
      z_layer: 2,
    };
    setParts((prev) => [...prev, newPart]);
    setSelectedPartIdx(parts.length);
  };

  const handleDeleteSelectedPart = () => {
    if (!selectedPart || selectedPart.semantic_label === 'body') return;
    setUseAutoPartsOnSave(false);
    setParts((prev) => prev.filter((_, idx) => idx !== selectedPartIdx));
    setSelectedPartIdx(0);
  };

  const handleSaveAndReprocess = async () => {
    setSaving(true);
    setError(null);
    try {
      await apiClient.reprocessDrawing(drawing.id, {
        perspective_corners_norm: customPerspectiveTouched ? corners : undefined,
        bg_sensitivity: bgSensitivity,
        morphology_profile: morphology,
        articulated_parts: useAutoPartsOnSave ? undefined : parts,
      });
      await onUpdated();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao reprocessar imagem.');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Estúdio de Processamento e Segmentação">
      <div
        className="modal-card"
        style={{ maxWidth: '940px', maxHeight: '92vh', overflowY: 'auto', padding: '1.35rem' }}
      >
        <div className="section-header" style={{ marginBottom: '0.85rem' }}>
          <div>
            <h3 style={{ margin: 0 }}>Estúdio de Imagem & Segmentação Assistida (Fase 2)</h3>
            <span className="muted" style={{ fontSize: '0.84rem' }}>
              Motor ativo: <code>{String(meta.background_removal_engine || 'opencv')}</code> •{' '}
              {parts.length} partes articuladas
            </span>
          </div>
          <button type="button" className="btn btn-secondary btn-sm" onClick={onClose}>
            <X size={16} /> Fechar
          </button>
        </div>

        {error && <div className="alert-box alert-error">{error}</div>}

        <div className="tabs-bar" style={{ marginBottom: '1rem' }}>
          <button
            type="button"
            className={`tab-btn ${tab === 'parts' ? 'active' : ''}`}
            onClick={() => setTab('parts')}
          >
            <Layers size={14} style={{ verticalAlign: 'middle', marginRight: '5px' }} />
            1. Partes & Pivôs 2.5D ({parts.length})
          </button>
          <button
            type="button"
            className={`tab-btn ${tab === 'perspective' ? 'active' : ''}`}
            onClick={() => setTab('perspective')}
          >
            <Crop size={14} style={{ verticalAlign: 'middle', marginRight: '5px' }} />
            2. Perspectiva & Fundo
          </button>
          <button
            type="button"
            className={`tab-btn ${tab === 'ready3d' ? 'active' : ''}`}
            onClick={() => setTab('ready3d')}
          >
            <Download size={14} style={{ verticalAlign: 'middle', marginRight: '5px' }} />
            3. Folha 1024×1024 p/ Geração 3D
          </button>
        </div>

        {tab === 'parts' && (
          <div className="grid-2">
            <div>
              <div
                onClick={handleCanvasClickForPivot}
                title="Clique na imagem para posicionar o ponto de articulação (pivô) da parte selecionada"
                style={{
                  position: 'relative',
                  width: '100%',
                  background: 'repeating-conic-gradient(#e2e8f0 0% 25%, #f8fafc 0% 50%) 50% / 18px 18px',
                  borderRadius: '12px',
                  overflow: 'hidden',
                  border: '1px solid #cbd5e1',
                  cursor: 'crosshair',
                }}
              >
                <img
                  src={drawing.segmented_url || drawing.corrected_url || drawing.original_url}
                  alt={character.name}
                  style={{ display: 'block', width: '100%', height: 'auto' }}
                />

                {/* Caixas e pivôs das partes */}
                {!useAutoPartsOnSave &&
                  parts.map((part, idx) => {
                    const color = PART_COLORS[idx % PART_COLORS.length];
                    const isSel = idx === selectedPartIdx;
                    const [bx, by, bw, bh] = part.bbox_norm;
                    const [px, py] = part.pivot_norm;

                    return (
                      <React.Fragment key={part.part_id}>
                        <div
                          style={{
                            position: 'absolute',
                            left: `${bx * 100}%`,
                            top: `${by * 100}%`,
                            width: `${bw * 100}%`,
                            height: `${bh * 100}%`,
                            border: `${isSel ? 3 : 1.5}px solid ${color}`,
                            background: isSel ? `${color}22` : 'transparent',
                            borderRadius: '6px',
                            pointerEvents: 'none',
                          }}
                        >
                          <span
                            style={{
                              background: color,
                              color: '#fff',
                              fontSize: '0.7rem',
                              fontWeight: 700,
                              padding: '1px 5px',
                              borderRadius: '4px',
                            }}
                          >
                            {part.display_name || part.semantic_label}
                          </span>
                        </div>
                        <div
                          title={`Pivô: ${part.semantic_label}`}
                          style={{
                            position: 'absolute',
                            left: `${px * 100}%`,
                            top: `${py * 100}%`,
                            width: isSel ? '16px' : '11px',
                            height: isSel ? '16px' : '11px',
                            transform: 'translate(-50%, -50%)',
                            borderRadius: '999px',
                            background: color,
                            border: '2px solid #ffffff',
                            boxShadow: '0 1px 4px rgba(0,0,0,0.45)',
                            pointerEvents: 'none',
                          }}
                        />
                      </React.Fragment>
                    );
                  })}
              </div>
              <p className="muted" style={{ fontSize: '0.82rem', marginTop: '0.45rem' }}>
                Toque/clique sobre a junta (ex.: ombro, pescoço, base da asa ou tentáculo) para posicionar a
                bolinha do pivô de rotação da parte selecionada.
              </p>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label>Morfologia base do personagem</label>
                <div style={{ display: 'flex', gap: '0.5rem' }}>
                  <select
                    className="select"
                    value={morphology}
                    onChange={(e) => setMorphology(e.target.value as MorphologyProfile)}
                  >
                    <option value="humanoid">Humanoide / Bípede</option>
                    <option value="quadruped">Quadrúpede</option>
                    <option value="winged">Alado / Voador</option>
                    <option value="tentacle">Tentáculos / Marinho</option>
                    <option value="floating">Flutuante / Cósmico</option>
                    <option value="2.5d_puppet">Recorte Livre 2.5D</option>
                  </select>
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    onClick={() => setUseAutoPartsOnSave(true)}
                    title="Recalcular partes automaticamente conforme a morfologia escolhida"
                  >
                    <RotateCcw size={14} /> Auto
                  </button>
                </div>
              </div>

              {useAutoPartsOnSave ? (
                <div className="alert-box alert-info" style={{ margin: 0 }}>
                  Ao clicar em <strong>Salvar e Reprocessar</strong>, o servidor recalculará automaticamente as
                  partes para a morfologia <strong>{morphology}</strong>.{' '}
                  <button
                    type="button"
                    className="btn btn-secondary btn-sm"
                    style={{ marginLeft: '0.5rem' }}
                    onClick={() => setUseAutoPartsOnSave(false)}
                  >
                    Voltar à edição manual
                  </button>
                </div>
              ) : (
                <>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <strong style={{ fontSize: '0.9rem' }}>Selecionar parte para ajustar:</strong>
                    <button type="button" className="btn btn-secondary btn-sm" onClick={handleAddPart}>
                      <Plus size={14} /> Nova Parte
                    </button>
                  </div>

                  <div className="anim-chips">
                    {parts.map((p, idx) => (
                      <button
                        key={p.part_id}
                        type="button"
                        className={`anim-chip ${idx === selectedPartIdx ? 'active' : ''}`}
                        onClick={() => setSelectedPartIdx(idx)}
                      >
                        {p.display_name || p.semantic_label}
                      </button>
                    ))}
                  </div>

                  {selectedPart && (
                    <div
                      style={{
                        background: '#f8fafc',
                        padding: '0.85rem',
                        borderRadius: '12px',
                        border: '1px solid #e2e8f0',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: '0.6rem',
                      }}
                    >
                      <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center' }}>
                        <select
                          className="select"
                          value={selectedPart.semantic_label}
                          onChange={(e) => {
                            const found = PART_LABEL_OPTIONS.find((o) => o.value === e.target.value);
                            setParts((prev) =>
                              prev.map((item, i) =>
                                i === selectedPartIdx
                                  ? {
                                      ...item,
                                      semantic_label: e.target.value,
                                      display_name: found?.label || e.target.value,
                                      z_layer: found?.defaultLayer ?? item.z_layer,
                                    }
                                  : item
                              )
                            );
                          }}
                        >
                          {PART_LABEL_OPTIONS.map((opt) => (
                            <option key={opt.value} value={opt.value}>
                              {opt.label} ({opt.value})
                            </option>
                          ))}
                        </select>

                        <select
                          className="select"
                          style={{ maxWidth: '125px' }}
                          value={selectedPart.side || ''}
                          onChange={(e) =>
                            setParts((prev) =>
                              prev.map((item, i) =>
                                i === selectedPartIdx ? { ...item, side: e.target.value || null } : item
                              )
                            )
                          }
                        >
                          <option value="">Centro</option>
                          <option value="left">Esquerda</option>
                          <option value="right">Direita</option>
                        </select>

                        {selectedPart.semantic_label !== 'body' && (
                          <button
                            type="button"
                            className="btn btn-danger btn-sm"
                            onClick={handleDeleteSelectedPart}
                            title="Remover parte"
                          >
                            <Trash2 size={14} />
                          </button>
                        )}
                      </div>

                      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.5rem', fontSize: '0.8rem' }}>
                        <label>
                          Posição X ({Math.round(selectedPart.bbox_norm[0] * 100)}%)
                          <input
                            type="range"
                            min={0}
                            max={0.95}
                            step={0.01}
                            value={selectedPart.bbox_norm[0]}
                            onChange={(e) => updateSelectedPartBbox(0, Number(e.target.value))}
                            style={{ width: '100%' }}
                          />
                        </label>
                        <label>
                          Posição Y ({Math.round(selectedPart.bbox_norm[1] * 100)}%)
                          <input
                            type="range"
                            min={0}
                            max={0.95}
                            step={0.01}
                            value={selectedPart.bbox_norm[1]}
                            onChange={(e) => updateSelectedPartBbox(1, Number(e.target.value))}
                            style={{ width: '100%' }}
                          />
                        </label>
                        <label>
                          Largura ({Math.round(selectedPart.bbox_norm[2] * 100)}%)
                          <input
                            type="range"
                            min={0.05}
                            max={1.0}
                            step={0.01}
                            value={selectedPart.bbox_norm[2]}
                            onChange={(e) => updateSelectedPartBbox(2, Number(e.target.value))}
                            style={{ width: '100%' }}
                          />
                        </label>
                        <label>
                          Altura ({Math.round(selectedPart.bbox_norm[3] * 100)}%)
                          <input
                            type="range"
                            min={0.05}
                            max={1.0}
                            step={0.01}
                            value={selectedPart.bbox_norm[3]}
                            onChange={(e) => updateSelectedPartBbox(3, Number(e.target.value))}
                            style={{ width: '100%' }}
                          />
                        </label>
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>
          </div>
        )}

        {tab === 'perspective' && (
          <div className="grid-2">
            <div>
              <div
                onClick={handleCanvasClickForCorner}
                style={{
                  position: 'relative',
                  width: '100%',
                  borderRadius: '12px',
                  overflow: 'hidden',
                  border: '1px solid #cbd5e1',
                  cursor: 'crosshair',
                }}
              >
                <img
                  src={drawing.original_url}
                  alt="Foto original para ajuste de perspectiva"
                  style={{ display: 'block', width: '100%', height: 'auto' }}
                />
                {corners.map((pt, idx) => (
                  <div
                    key={idx}
                    style={{
                      position: 'absolute',
                      left: `${pt[0] * 100}%`,
                      top: `${pt[1] * 100}%`,
                      transform: 'translate(-50%, -50%)',
                      width: idx === activeCornerIdx ? '24px' : '18px',
                      height: idx === activeCornerIdx ? '24px' : '18px',
                      borderRadius: '999px',
                      background: idx === activeCornerIdx ? '#2563eb' : '#f59e0b',
                      color: '#fff',
                      fontSize: '0.72rem',
                      fontWeight: 800,
                      display: 'flex',
                      alignItems: 'center',
                      justifyContent: 'center',
                      border: '2px solid #ffffff',
                      pointerEvents: 'none',
                    }}
                  >
                    {idx + 1}
                  </div>
                ))}
              </div>
            </div>

            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.9rem' }}>
              <h4 style={{ margin: 0 }}>Retificação Assistida de 4 Cantos</h4>
              <p className="muted" style={{ fontSize: '0.86rem', margin: 0 }}>
                Caso a foto tenha sido tirada inclinada sobre a carteira, selecione cada canto abaixo e toque
                sobre o respectivo canto da folha na imagem ao lado:
              </p>
              <div className="anim-chips">
                {CORNER_NAMES.map((name, idx) => (
                  <button
                    key={idx}
                    type="button"
                    className={`anim-chip ${activeCornerIdx === idx ? 'active' : ''}`}
                    onClick={() => setActiveCornerIdx(idx)}
                  >
                    {name}
                  </button>
                ))}
              </div>

              <div className="form-group" style={{ marginTop: '0.5rem' }}>
                <label>
                  Sensibilidade de remoção do fundo do papel: <strong>{bgSensitivity}</strong>
                </label>
                <input
                  type="range"
                  min={8}
                  max={65}
                  step={1}
                  value={bgSensitivity}
                  onChange={(e) => setBgSensitivity(Number(e.target.value))}
                />
                <small className="muted">
                  Valores menores preservam tons pastel bem claros; valores maiores removem sombras intensas do papel.
                </small>
              </div>
            </div>
          </div>
        )}

        {tab === 'ready3d' && (
          <div className="grid-2">
            <div className="card" style={{ textAlign: 'center' }}>
              <h4 style={{ marginTop: 0 }}>Ativo 1024×1024 Pronto para Image-to-3D</h4>
              {drawing.ready_for_3d_url ? (
                <>
                  <img
                    src={drawing.ready_for_3d_url}
                    alt="Ativo 1024x1024 para geração 3D"
                    style={{
                      maxWidth: '260px',
                      width: '100%',
                      borderRadius: '12px',
                      border: '1px solid #cbd5e1',
                      background: 'repeating-conic-gradient(#e2e8f0 0% 25%, #ffffff 0% 50%) 50% / 16px 16px',
                    }}
                  />
                  <div style={{ marginTop: '0.85rem' }}>
                    <a
                      href={drawing.ready_for_3d_url}
                      download={`${character.name}_1024_3d_ready.png`}
                      className="btn btn-primary btn-sm"
                    >
                      <Download size={15} /> Baixar PNG 1024×1024 (Tripo / Meshy)
                    </a>
                  </div>
                </>
              ) : (
                <p className="muted">Clique em Salvar e Reprocessar para gerar o quadro 1024×1024.</p>
              )}
            </div>

            <div className="card" style={{ textAlign: 'center' }}>
              <h4 style={{ marginTop: 0 }}>Máscara Alfa Extraída</h4>
              {drawing.mask_url ? (
                <img
                  src={drawing.mask_url}
                  alt="Máscara alfa"
                  style={{
                    maxWidth: '260px',
                    width: '100%',
                    borderRadius: '12px',
                    border: '1px solid #cbd5e1',
                  }}
                />
              ) : (
                <p className="muted">Máscara alfa disponível após processamento.</p>
              )}
            </div>
          </div>
        )}

        <div
          style={{
            display: 'flex',
            justifyContent: 'flex-end',
            gap: '0.65rem',
            marginTop: '1.25rem',
            paddingTop: '0.9rem',
            borderTop: '1px solid #e2e8f0',
          }}
        >
          <button type="button" className="btn btn-secondary" onClick={onClose}>
            Cancelar
          </button>
          <button
            type="button"
            className="btn btn-emerald"
            disabled={saving}
            onClick={handleSaveAndReprocess}
          >
            <Check size={18} />
            {saving ? 'Reprocessando com OpenCV...' : 'Salvar e Reprocessar Imagem'}
          </button>
        </div>
      </div>
    </div>
  );
};
