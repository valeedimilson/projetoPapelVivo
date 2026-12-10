import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Compass, Home, PlusCircle, ShieldCheck, Sparkles } from 'lucide-react';

export const Layout: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const location = useLocation();
  const isActive = (path: string) =>
    path === '/' ? location.pathname === '/' : location.pathname.startsWith(path);

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <Link to="/" className="brand-link">
            <img src="/icon.svg" alt="Desenho Vivo AR" className="brand-icon" />
            <span>Desenho Vivo AR</span>
          </Link>
          <nav className="nav-links" aria-label="Navegação principal">
            <Link to="/" className={`nav-pill ${isActive('/') ? 'active' : ''}`}>
              <Home size={16} />
              <span>Início</span>
            </Link>
            <Link to="/criar" className={`nav-pill ${isActive('/criar') ? 'active' : ''}`}>
              <PlusCircle size={16} />
              <span>Criar</span>
            </Link>
            <Link
              to="/meus-personagens"
              className={`nav-pill ${isActive('/meus-personagens') ? 'active' : ''}`}
            >
              <Sparkles size={16} />
              <span>Meus Personagens</span>
            </Link>
            <Link to="/explorar" className={`nav-pill ${isActive('/explorar') ? 'active' : ''}`}>
              <Compass size={16} />
              <span>Explorar</span>
            </Link>
            <Link to="/admin" className={`nav-pill ${isActive('/admin') ? 'active' : ''}`}>
              <ShieldCheck size={16} />
              <span>Admin</span>
            </Link>
          </nav>
        </div>
      </header>
      <main className="main-container">{children}</main>
    </div>
  );
};
