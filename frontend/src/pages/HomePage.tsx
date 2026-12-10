import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Camera, Compass, Layers, PlusCircle, Sparkles, Wand2 } from 'lucide-react';
import { apiClient } from '../services/apiClient';
import type { CharacterOut } from '../types/api';
import { StatusBadge } from '../components/StatusBadge';

export const HomePage: React.FC = () => {
  const [featured, setFeatured] = useState<CharacterOut[]>([]);

  useEffect(() => {
    apiClient
      .listCharacters({ showcaseOnly: true })
      .then((items) => setFeatured(items.slice(0, 3)))
      .catch(() => setFeatured([]));
  }, []);

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '2rem' }}>
      <section className="hero-card">
        <div>
          <div className="hero-badge">
            <Sparkles size={15} />
            <span>PWA Educacional • Realidade Aumentada Web</span>
          </div>
          <h1 className="hero-title">Seu desenho ganha volume, vida e salta para fora do papel!</h1>
          <p className="hero-subtitle">
            O <strong>Desenho Vivo AR</strong> transforma personagens desenhados à mão pelos alunos em
            modelos tridimensionais animados, preservando os traços originais e projetando o personagem
            sobre a própria folha através da câmera do celular.
          </p>
          <div className="hero-actions">
            <Link to="/criar" className="btn btn-accent">
              <PlusCircle size={20} />
              Criar personagem
            </Link>
            <Link to="/meus-personagens" className="btn btn-glass">
              <Sparkles size={19} />
              Meus personagens
            </Link>
            <Link to="/explorar" className="btn btn-glass">
              <Compass size={19} />
              Explorar
            </Link>
          </div>
        </div>

        <div
          className="card"
          style={{
            background: 'rgba(255, 255, 255, 0.13)',
            borderColor: 'rgba(255, 255, 255, 0.25)',
            color: '#ffffff',
          }}
        >
          <h3 style={{ marginTop: 0, marginBottom: '0.9rem', fontSize: '1.1rem' }}>
            Como funciona na sala de aula
          </h3>
          <ol style={{ margin: 0, paddingLeft: '1.2rem', display: 'flex', flexDirection: 'column', gap: '0.65rem', lineHeight: 1.45 }}>
            <li>
              <strong>Desenhe no papel:</strong> use lápis de cor, giz ou canetinha com bom contraste.
            </li>
            <li>
              <strong>Fotografe ou envie:</strong> o sistema corrige iluminação e separa o fundo.
            </li>
            <li>
              <strong>Modelo 3D híbrido:</strong> importe um GLB gratuito (Tripo/Meshy) ou ative o modo 2.5D fiel.
            </li>
            <li>
              <strong>Aponte a câmera:</strong> reconheça a folha e veja o personagem saltar do papel!
            </li>
          </ol>
        </div>
      </section>

      <section className="grid-3">
        <div className="card">
          <Camera size={28} color="#2563eb" />
          <h3 style={{ marginBottom: '0.4rem' }}>Rastreamento da Folha Real</h3>
          <p className="muted" style={{ margin: 0, lineHeight: 1.5 }}>
            Cada desenho gera seu próprio alvo MindAR (<code>.mind</code>), vinculando o personagem
            exatamente sobre a folha desenhada pelo estudante.
          </p>
        </div>
        <div className="card">
          <Layers size={28} color="#10b981" />
          <h3 style={{ marginBottom: '0.4rem' }}>Identidade Visual Preservada</h3>
          <p className="muted" style={{ margin: 0, lineHeight: 1.5 }}>
            Suporte completo a modelos GLB externos e fallback híbrido 2.5D em camadas que mantém 100%
            dos traços originais da criança.
          </p>
        </div>
        <div className="card">
          <Wand2 size={28} color="#f59e0b" />
          <h3 style={{ marginBottom: '0.4rem' }}>Animações por Morfologia</h3>
          <p className="muted" style={{ margin: 0, lineHeight: 1.5 }}>
            Salto para fora do papel, caminhada, dança, giro e aceno adaptados para humanoides,
            quadrúpedes, alados, tentáculos ou flutuantes.
          </p>
        </div>
      </section>

      {featured.length > 0 && (
        <section>
          <div className="section-header">
            <h2 className="section-title">Personagens Recentes</h2>
            <Link to="/explorar" className="btn btn-secondary btn-sm">
              Ver galeria completa
            </Link>
          </div>
          <div className="grid-3">
            {featured.map((char) => (
              <Link key={char.id} to={`/personagens/${char.id}`} className="card character-card">
                <div className="character-thumb-wrap">
                  <img
                    src={char.drawing.segmented_url || char.drawing.preview_url || char.drawing.original_url}
                    alt={char.name}
                  />
                </div>
                <div className="character-card-body">
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem' }}>
                    <strong style={{ fontSize: '1.05rem' }}>{char.name}</strong>
                    <StatusBadge state={char.status} />
                  </div>
                  <span className="muted" style={{ fontSize: '0.85rem' }}>
                    {char.drawing.author_nickname ? `Autor: ${char.drawing.author_nickname} • ` : ''}
                    Perfil: {char.morphology_profile}
                  </span>
                </div>
              </Link>
            ))}
          </div>
        </section>
      )}
    </div>
  );
};
