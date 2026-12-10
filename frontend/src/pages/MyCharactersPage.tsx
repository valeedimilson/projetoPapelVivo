import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { PlusCircle, Sparkles } from 'lucide-react';
import { apiClient } from '../services/apiClient';
import { getMyCharacterIds } from '../services/localLibrary';
import type { CharacterOut } from '../types/api';
import { StatusBadge } from '../components/StatusBadge';

export const MyCharactersPage: React.FC = () => {
  const [characters, setCharacters] = useState<CharacterOut[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    const savedIds = getMyCharacterIds();
    if (savedIds.length === 0) {
      setCharacters([]);
      setLoading(false);
      return;
    }
    apiClient
      .listCharacters({ ids: savedIds })
      .then((data) => setCharacters(data))
      .catch(() => setCharacters([]))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div>
      <div className="section-header">
        <div>
          <h1 className="section-title">Meus Personagens</h1>
          <p className="muted" style={{ margin: '0.25rem 0 0' }}>
            Personagens criados neste dispositivo.
          </p>
        </div>
        <Link to="/criar" className="btn btn-primary">
          <PlusCircle size={18} />
          Novo Personagem
        </Link>
      </div>

      {loading ? (
        <div className="card">Carregando seus personagens...</div>
      ) : characters.length === 0 ? (
        <div className="card" style={{ textAlign: 'center', padding: '2.5rem 1.5rem' }}>
          <Sparkles size={40} color="#2563eb" style={{ marginBottom: '0.75rem' }} />
          <h3 style={{ marginTop: 0 }}>Você ainda não criou nenhum personagem neste navegador</h3>
          <p className="muted">
            Fotografe um desenho feito à mão ou explore os exemplos criados pela turma!
          </p>
          <div style={{ display: 'flex', gap: '0.75rem', justifyContent: 'center', flexWrap: 'wrap' }}>
            <Link to="/criar" className="btn btn-primary">
              Criar meu primeiro personagem
            </Link>
            <Link to="/explorar" className="btn btn-secondary">
              Explorar galeria
            </Link>
          </div>
        </div>
      ) : (
        <div className="grid-3">
          {characters.map((char) => (
            <Link key={char.id} to={`/personagens/${char.id}`} className="card character-card">
              <div className="character-thumb-wrap">
                <img
                  src={char.drawing.segmented_url || char.drawing.preview_url || char.drawing.original_url}
                  alt={char.name}
                />
              </div>
              <div className="character-card-body">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem' }}>
                  <strong>{char.name}</strong>
                  <StatusBadge state={char.status} />
                </div>
                <span className="muted" style={{ fontSize: '0.85rem' }}>
                  Morfologia: {char.morphology_profile} • Modo: {char.render_mode === '3d_glb' ? '3D GLB' : '2.5D Fiel'}
                </span>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
};
