import React, { Suspense, lazy } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import { HomePage } from './pages/HomePage';
import { CreateCharacterPage } from './pages/CreateCharacterPage';
import { ProcessingPage } from './pages/ProcessingPage';
import { MyCharactersPage } from './pages/MyCharactersPage';
import { ExplorePage } from './pages/ExplorePage';

// Carregamento sob demanda (lazy chunks) dos motores pesados Three.js / MindAR para smartphones
const CharacterDetailPage = lazy(() =>
  import('./pages/CharacterDetailPage').then((m) => ({ default: m.CharacterDetailPage }))
);
const ARViewPage = lazy(() =>
  import('./pages/ARViewPage').then((m) => ({ default: m.ARViewPage }))
);
const AdminPage = lazy(() =>
  import('./pages/AdminPage').then((m) => ({ default: m.AdminPage }))
);

export const App: React.FC = () => {
  return (
    <BrowserRouter>
      <Suspense fallback={<div className="main-container"><div className="card">Carregando módulo 3D/AR...</div></div>}>
        <Routes>
          {/* Experiência AR em tela cheia sem cabeçalho para imersão máxima */}
          <Route path="/ar/:characterId" element={<ARViewPage />} />

          {/* Demais telas dentro do shell educacional responsivo */}
          <Route
            path="*"
            element={
              <Layout>
                <Routes>
                  <Route path="/" element={<HomePage />} />
                  <Route path="/criar" element={<CreateCharacterPage />} />
                  <Route path="/processamento/:jobId" element={<ProcessingPage />} />
                  <Route path="/meus-personagens" element={<MyCharactersPage />} />
                  <Route path="/explorar" element={<ExplorePage />} />
                  <Route path="/personagens/:characterId" element={<CharacterDetailPage />} />
                  <Route path="/admin" element={<AdminPage />} />
                  <Route path="*" element={<Navigate to="/" replace />} />
                </Routes>
              </Layout>
            }
          />
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
};
