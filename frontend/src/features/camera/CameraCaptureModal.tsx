import React, { useEffect, useRef, useState } from 'react';
import { Camera, RefreshCw, X } from 'lucide-react';

interface CameraCaptureModalProps {
  onCapture: (file: File) => void;
  onClose: () => void;
}

export const CameraCaptureModal: React.FC<CameraCaptureModalProps> = ({ onCapture, onClose }) => {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [facingMode, setFacingMode] = useState<'environment' | 'user'>('environment');
  const [error, setError] = useState<string | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let active = true;

    const startCamera = async () => {
      setReady(false);
      setError(null);
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((t) => t.stop());
      }

      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        setError(
          'Seu navegador não disponibilizou acesso direto à câmera (verifique se está usando HTTPS ou localhost).'
        );
        return;
      }

      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          video: {
            facingMode: { ideal: facingMode },
            width: { ideal: 1600 },
            height: { ideal: 1200 },
          },
          audio: false,
        });

        if (!active) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        streamRef.current = stream;
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          await videoRef.current.play();
          setReady(true);
        }
      } catch (err) {
        setError(
          err instanceof Error
            ? `Permissão de câmera negada ou indisponível: ${err.message}`
            : 'Não foi possível acessar a câmera.'
        );
      }
    };

    startCamera();

    return () => {
      active = false;
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((t) => t.stop());
      }
    };
  }, [facingMode]);

  const handleTakePhoto = () => {
    const video = videoRef.current;
    if (!video || !ready) return;

    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth || 1280;
    canvas.height = video.videoHeight || 960;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    canvas.toBlob(
      (blob) => {
        if (!blob) return;
        const file = new File([blob], `desenho_camera_${Date.now()}.jpg`, { type: 'image/jpeg' });
        onCapture(file);
      },
      'image/jpeg',
      0.92
    );
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Fotografar desenho">
      <div className="modal-card">
        <div className="section-header" style={{ marginBottom: '0.75rem' }}>
          <h3 style={{ margin: 0 }}>Fotografar Folha do Desenho</h3>
          <button type="button" className="btn btn-secondary btn-sm" onClick={onClose}>
            <X size={16} /> Fechar
          </button>
        </div>

        {error ? (
          <div className="alert-box alert-error">{error}</div>
        ) : (
          <div
            style={{
              position: 'relative',
              borderRadius: '14px',
              overflow: 'hidden',
              background: '#0f172a',
              aspectRatio: '4 / 3',
              marginBottom: '1rem',
            }}
          >
            <video
              ref={videoRef}
              playsInline
              muted
              style={{ width: '100%', height: '100%', objectFit: 'cover' }}
            />
            <div
              style={{
                position: 'absolute',
                inset: '10%',
                border: '2px dashed rgba(255,255,255,0.75)',
                borderRadius: '12px',
                pointerEvents: 'none',
              }}
            />
          </div>
        )}

        <p className="muted" style={{ fontSize: '0.88rem', marginTop: 0 }}>
          Posicione a folha inteira bem iluminada dentro do quadro pontilhado, evitando sombras fortes.
        </p>

        <div style={{ display: 'flex', gap: '0.65rem', justifyContent: 'flex-end', flexWrap: 'wrap' }}>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => setFacingMode((prev) => (prev === 'environment' ? 'user' : 'environment'))}
          >
            <RefreshCw size={16} /> Trocar câmera
          </button>
          <button type="button" className="btn btn-primary" disabled={!ready} onClick={handleTakePhoto}>
            <Camera size={18} /> Capturar Foto
          </button>
        </div>
      </div>
    </div>
  );
};
