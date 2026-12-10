import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Camera, PlusCircle } from 'lucide-react';
import { apiClient } from '../services/apiClient';
import type { CharacterOut } from '../types/api';
import { StatusBadge } from '../components/StatusBadge';

export const ExplorePage: React.FC = () => {
  const [characters, setCharacters] = useState<CharacterOut[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiClient
      .listCharacters({ showcaseOnly: true })
      .then((list) => setCharacters(list))
      .catch(() => setCharacters([]))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div>
      <div className="section-header">
        <div>
          <h1 className="section-title">Explorar Personagens da Turma</h1>
          <p className="muted" style={{ margin: '0.25rem 0 0' }}>
            Selecione um personagem para inspecionar em 3D, imprimir a folha de referência e testar em AR.
          </p>
        </div>
        <Link to="/criar" className="btn btn-primary">
          <PlusCircle size={18} />
          Criar Personagem
        </Link>
      </div>

      {loading ? (
        <div className="card">Carregando galeria...</div>
      ) : characters.length === 0 ? (
        <div className="card" style={{ textAlign: 'center', padding: '2.5rem 1.5rem' }}>
          <h3 style={{ marginTop: 0 }}>Nenhum personagem publicado ainda</h3>
          <p className="muted">
            Envie o primeiro desenho ou gere o personagem demonstrativo com 1 clique no Painel Administrativo.
          </p>
          <div style={{ display: 'flex', gap: '0.75rem', justifyContent: 'center', flexWrap: 'wrap' }}>
            <Link to="/criar" className="btn btn-primary">
              Enviar desenho
            </Link>
            <Link to="/admin" className="btn btn-secondary">
              Abrir Painel Administrativo
            </Link>
          </div>
        </div>
      ) : (
        <div className="grid-3">
          {characters.map((char) => (
            <div key={char.id} className="card character-card">
              <Link to={`/personagens/${char.id}`} className="character-thumb-wrap">
                <img
                  src={char.drawing.segmented_url || char.drawing.preview_url || char.drawing.original_url}
                  alt={char.name}
                />
              </Link>
              <div className="character-card-body">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem' }}>
                  <Link to={`/personagens/${char.id}`} style={{ fontWeight: 700, fontSize: '1.05rem' }}>
                    {char.name}
                  </Link>
                  <StatusBadge state={char.status} />
                </div>
                <span className="muted" style={{ fontSize: '0.84rem' }}>
                  {char.drawing.author_nickname ? `${char.drawing.author_nickname} • ` : ''}
                  {char.active_model ? 'Modelo GLB 3D ativo' : 'Prévia 2.5D disponível'}
                </span>
                <div style={{ display: 'flex', gap: '0.5rem', marginTop: 'auto', paddingTop: '0.4rem' }}>
                  <Link to={`/personagens/${char.id}`} className="btn btn-secondary btn-sm" style={{ flex: 1 }}>
                    Ver em 3D
                  </Link>
                  <Link to={`/ar/${char.id}`} className="btn btn-primary btn-sm" style={{ flex: 1 }}>
                    <Camera size={15} /> Abrir AR
                  </Link>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
