import React, { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Camera, Check, History, ImagePlus, Upload } from 'lucide-react';
import { apiClient } from '../services/apiClient';
import { rememberMyCharacterId } from '../services/localLibrary';
import type { DrawingOut, MorphologyProfile } from '../types/api';
import { CameraCaptureModal } from '../features/camera/CameraCaptureModal';

const MORPHOLOGY_OPTIONS: { value: MorphologyProfile; label: string; hint: string }[] = [
  { value: 'humanoid', label: 'Humanoide / Bípede', hint: 'Robôs, heróis, monstros com duas pernas' },
  { value: 'quadruped', label: 'Quadrúpede', hint: 'Cães, gatos, cavalos, dinossauros de 4 patas' },
  { value: 'winged', label: 'Alado / Voador', hint: 'Pássaros, fadas, dragões, borboletas' },
  { value: 'tentacle', label: 'Tentáculos / Flexível', hint: 'Polvos, criaturas marinhas, plantas vivas' },
  { value: 'floating', label: 'Flutuante / Cósmico', hint: 'Fantasmas amigáveis, planetas, nuvens, naves' },
  { value: '2.5d_puppet', label: 'Recorte Artístico 2.5D', hint: 'Preservação literal em relevo do desenho' },
];

export const CreateCharacterPage: React.FC = () => {
  const navigate = useNavigate();
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [reuseDrawingId, setReuseDrawingId] = useState<string>('');
  const [previousDrawings, setPreviousDrawings] = useState<DrawingOut[]>([]);

  const [characterName, setCharacterName] = useState('');
  const [authorNickname, setAuthorNickname] = useState('');
  const [morphology, setMorphology] = useState<MorphologyProfile>('humanoid');

  const [cameraOpen, setCameraOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiClient
      .listDrawings()
      .then((list) => setPreviousDrawings(list.slice(0, 20)))
      .catch(() => setPreviousDrawings([]));
  }, []);

  useEffect(() => {
    if (!selectedFile) return;
    const objectUrl = URL.createObjectURL(selectedFile);
    setPreviewUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [selectedFile]);

  const handleFileInput = (ev: React.ChangeEvent<HTMLInputElement>) => {
    const file = ev.target.files?.[0];
    if (!file) return;
    setReuseDrawingId('');
    setSelectedFile(file);
    if (!characterName) {
      const baseName = file.name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' ');
      setCharacterName(baseName.slice(0, 40));
    }
  };

  const handleSelectReuseDrawing = (drawingId: string) => {
    setReuseDrawingId(drawingId);
    setSelectedFile(null);
    const found = previousDrawings.find((d) => d.id === drawingId);
    if (found) {
      setPreviewUrl(found.original_url);
      if (!characterName) {
        setCharacterName(`${found.title} (Novo)`);
      }
    } else {
      setPreviewUrl(null);
    }
  };

  const handleSubmit = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setError(null);

    if (!selectedFile && !reuseDrawingId) {
      setError('Fotografe o desenho, escolha uma imagem da galeria ou selecione um desenho anterior.');
      return;
    }

    const finalName = characterName.trim() || 'Meu Personagem Vivo';
    setSubmitting(true);
    try {
      const response = await apiClient.uploadDrawing({
        file: selectedFile || undefined,
        reuseDrawingId: reuseDrawingId || undefined,
        title: finalName,
        characterName: finalName,
        authorNickname: authorNickname.trim() || undefined,
        morphologyProfile: morphology,
      });
      rememberMyCharacterId(response.character_id);
      navigate(`/processamento/${response.job_id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao enviar o desenho.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div>
      <div className="section-header">
        <div>
          <h1 className="section-title">Criar Novo Personagem</h1>
          <p className="muted" style={{ margin: '0.25rem 0 0' }}>
            Fotografe o desenho feito em folha de papel ou escolha uma imagem nítida da galeria.
          </p>
        </div>
      </div>

      {error && <div className="alert-box alert-error">{error}</div>}

      <form onSubmit={handleSubmit} className="grid-2">
        <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          <h3 style={{ margin: 0 }}>1. Imagem do Desenho</h3>

          <div style={{ display: 'flex', gap: '0.65rem', flexWrap: 'wrap' }}>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => setCameraOpen(true)}
            >
              <Camera size={18} />
              Fotografar desenho
            </button>

            <label className="btn btn-secondary" style={{ cursor: 'pointer' }}>
              <ImagePlus size={18} />
              Escolher da galeria
              <input
                type="file"
                accept="image/png,image/jpeg,image/webp"
                onChange={handleFileInput}
                style={{ display: 'none' }}
              />
            </label>
          </div>

          {previousDrawings.length > 0 && (
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label htmlFor="reuse-select">
                <History size={14} style={{ verticalAlign: 'middle', marginRight: '4px' }} />
                Ou reutilizar um desenho já enviado:
              </label>
              <select
                id="reuse-select"
                className="select"
                value={reuseDrawingId}
                onChange={(e) => handleSelectReuseDrawing(e.target.value)}
              >
                <option value="">-- Não reutilizar (enviar nova imagem) --</option>
                {previousDrawings.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.title} ({d.width}x{d.height}px)
                  </option>
                ))}
              </select>
            </div>
          )}

          <div
            style={{
              border: '2px dashed #cbd5e1',
              borderRadius: '14px',
              background: '#f8fafc',
              minHeight: '270px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              overflow: 'hidden',
              padding: '0.75rem',
            }}
          >
            {previewUrl ? (
              <img
                src={previewUrl}
                alt="Pré-visualização do desenho selecionado"
                style={{ maxWidth: '100%', maxHeight: '340px', objectFit: 'contain', borderRadius: '10px' }}
              />
            ) : (
              <div className="muted" style={{ textAlign: 'center', padding: '1.5rem' }}>
                <Upload size={36} style={{ opacity: 0.45, marginBottom: '0.5rem' }} />
                <div>Nenhuma imagem selecionada ainda.</div>
                <small>Formatos aceitos: PNG, JPG ou WEBP (mín. 320x320px, máx. 15 MB).</small>
              </div>
            )}
          </div>
        </div>

        <div className="card" style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
          <h3 style={{ margin: 0 }}>2. Identidade do Personagem</h3>

          <div className="form-group">
            <label htmlFor="char-name">Nome do personagem *</label>
            <input
              id="char-name"
              className="input"
              type="text"
              required
              maxLength={120}
              placeholder="Ex.: Dragão Solar, Robô Amigo..."
              value={characterName}
              onChange={(e) => setCharacterName(e.target.value)}
            />
          </div>

          <div className="form-group">
            <label htmlFor="author-nick">Apelido ou Turma (opcional — proteção de privacidade)</label>
            <input
              id="author-nick"
              className="input"
              type="text"
              maxLength={60}
              placeholder="Ex.: Lucas - 4º Ano B (não informe dados sensíveis)"
              value={authorNickname}
              onChange={(e) => setAuthorNickname(e.target.value)}
            />
          </div>

          <div className="form-group">
            <label htmlFor="morph-select">Estrutura do personagem (perfil de animação)</label>
            <select
              id="morph-select"
              className="select"
              value={morphology}
              onChange={(e) => setMorphology(e.target.value as MorphologyProfile)}
            >
              {MORPHOLOGY_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label} — {opt.hint}
                </option>
              ))}
            </select>
          </div>

          <div className="alert-box alert-info" style={{ marginBottom: '0.5rem' }}>
            <strong>Preservação do seu desenho:</strong> após o envio, o sistema recortará seu desenho
            automaticamente e preparará o personagem para receber o modelo 3D gratuito ou o modo híbrido 2.5D.
          </div>

          <button
            type="submit"
            className="btn btn-emerald"
            disabled={submitting || (!selectedFile && !reuseDrawingId)}
            style={{ marginTop: 'auto', padding: '0.95rem 1.4rem', fontSize: '1.02rem' }}
          >
            <Check size={20} />
            {submitting ? 'Enviando e validando imagem...' : 'Confirmar e Processar Desenho'}
          </button>
        </div>
      </form>

      {cameraOpen && (
        <CameraCaptureModal
          onCapture={(file) => {
            setReuseDrawingId('');
            setSelectedFile(file);
            if (!characterName) {
              setCharacterName('Meu Desenho da Câmera');
            }
            setCameraOpen(false);
          }}
          onClose={() => setCameraOpen(false)}
        />
      )}
    </div>
  );
};
