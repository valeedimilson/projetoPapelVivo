import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Box,
  Cpu,
  Download,
  ExternalLink,
  FolderPlus,
  LogOut,
  RefreshCw,
  ShieldCheck,
  Sliders,
  Sparkles,
  Trash2,
  Upload,
} from 'lucide-react';
import { apiClient, getStoredAdminToken, setStoredAdminToken } from '../services/apiClient';
import type {
  AdminAuditLogOut,
  AdminSummaryOut,
  ApiUsageOut,
  CharacterOut,
  MorphologyProfile,
  ProcessingJobOut,
  ProjectOut,
  RenderMode,
} from '../types/api';
import { StatusBadge } from '../components/StatusBadge';
import { SegmentationStudioModal } from '../features/drawings/SegmentationStudioModal';
import { compileAndUploadMindARTarget } from '../features/augmented-reality/mindarCompiler';

type AdminTab = 'characters' | 'projects' | 'jobs' | 'providers';

export const AdminPage: React.FC = () => {
  const [adminEmail, setAdminEmail] = useState<string | null>(null);
  const [loginEmail, setLoginEmail] = useState('admin@desenhovivo.edu.br');
  const [loginPassword, setLoginPassword] = useState('');
  const [authLoading, setAuthLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<AdminTab>('characters');
  const [summary, setSummary] = useState<AdminSummaryOut | null>(null);
  const [characters, setCharacters] = useState<CharacterOut[]>([]);
  const [projects, setProjects] = useState<ProjectOut[]>([]);
  const [jobs, setJobs] = useState<ProcessingJobOut[]>([]);
  const [apiUsage, setApiUsage] = useState<ApiUsageOut[]>([]);
  const [auditLogs, setAuditLogs] = useState<AdminAuditLogOut[]>([]);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [studioChar, setStudioChar] = useState<CharacterOut | null>(null);

  // Novo projeto
  const [projName, setProjName] = useState('');
  const [projClass, setProjClass] = useState('');
  const [projRetention, setProjRetention] = useState(90);

  const loadAdminDashboard = async () => {
    try {
      const [sumData, charData, projData, jobData, usageData, logsData] = await Promise.all([
        apiClient.getAdminSummary(),
        apiClient.listCharacters(),
        apiClient.listProjects(),
        apiClient.listJobs(),
        apiClient.listApiUsage(),
        apiClient.listAuditLogs(),
      ]);
      setSummary(sumData);
      setCharacters(charData);
      setProjects(projData);
      setJobs(jobData);
      setApiUsage(usageData);
      setAuditLogs(logsData);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha ao carregar dados administrativos.');
    }
  };

  useEffect(() => {
    const token = getStoredAdminToken();
    if (!token) {
      setAuthLoading(false);
      return;
    }
    apiClient
      .getMe()
      .then(async (me) => {
        setAdminEmail(me.email);
        await loadAdminDashboard();
      })
      .catch(() => {
        setStoredAdminToken(null);
        setAdminEmail(null);
      })
      .finally(() => setAuthLoading(false));
  }, []);

  const handleLogin = async (ev: React.FormEvent) => {
    ev.preventDefault();
    setError(null);
    try {
      const res = await apiClient.login(loginEmail, loginPassword);
      setAdminEmail(res.email);
      setLoginPassword('');
      await loadAdminDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Credenciais inválidas.');
    }
  };

  const handleLogout = () => {
    setStoredAdminToken(null);
    setAdminEmail(null);
  };

  const handleImportGLB = async (characterId: string, file: File) => {
    setBusyId(characterId);
    setError(null);
    setFeedback(null);
    try {
      const updated = await apiClient.importCharacterGLB(characterId, file);
      setFeedback(
        `Modelo GLB importado e validado para "${updated.name}" (${
          updated.active_model?.validation_report.vertex_count ?? 0
        } vértices).`
      );
      await loadAdminDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha ao validar/importar arquivo GLB.');
    } finally {
      setBusyId(null);
    }
  };

  const handleGenerateHybridGLB = async (characterId: string) => {
    setBusyId(characterId);
    setError(null);
    setFeedback(null);
    try {
      const updated = await apiClient.generateHybridGLB(characterId);
      setFeedback(`Modelo GLB híbrido fiel ao desenho gerado para "${updated.name}".`);
      await loadAdminDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao gerar GLB híbrido.');
    } finally {
      setBusyId(null);
    }
  };

  const handleCompileTarget = async (char: CharacterOut) => {
    setBusyId(char.id);
    setError(null);
    setFeedback(null);
    try {
      const refUrl = char.drawing.corrected_url || char.drawing.original_url;
      await compileAndUploadMindARTarget({
        characterId: char.id,
        referenceImageUrl: refUrl,
      });
      setFeedback(`Arquivo MindAR (.mind) compilado e associado a "${char.name}"!`);
      await loadAdminDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha na compilação MindAR.');
    } finally {
      setBusyId(null);
    }
  };

  const handleUploadMindFile = async (characterId: string, file: File) => {
    setBusyId(characterId);
    setError(null);
    try {
      await apiClient.uploadARTarget(characterId, file, file.name);
      setFeedback('Arquivo .mind enviado e associado com sucesso!');
      await loadAdminDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha ao enviar arquivo .mind.');
    } finally {
      setBusyId(null);
    }
  };

  const handleSeedDemo = async () => {
    setBusyId('seed');
    setError(null);
    setFeedback(null);
    try {
      const demoChar = await apiClient.seedDemoCharacter();
      setFeedback(
        `Personagem demonstrativo "${demoChar.name}" criado com folha imprimível e modelo GLB!`
      );
      await loadAdminDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erro ao criar personagem demonstrativo.');
    } finally {
      setBusyId(null);
    }
  };

  const handleCreateProject = async (ev: React.FormEvent) => {
    ev.preventDefault();
    if (!projName.trim()) return;
    setError(null);
    try {
      await apiClient.createProject({
        name: projName.trim(),
        school_class: projClass.trim() || undefined,
        retention_days: projRetention,
      });
      setProjName('');
      setProjClass('');
      setFeedback('Projeto escolar criado com sucesso.');
      await loadAdminDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Falha ao criar projeto.');
    }
  };

  if (authLoading) {
    return <div className="card">Verificando sessão administrativa...</div>;
  }

  if (!adminEmail) {
    return (
      <div style={{ maxWidth: '460px', margin: '2rem auto' }} className="card">
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', marginBottom: '0.75rem' }}>
          <ShieldCheck size={26} color="#2563eb" />
          <h2 style={{ margin: 0 }}>Painel Administrativo</h2>
        </div>
        <p className="muted" style={{ fontSize: '0.9rem', marginTop: 0 }}>
          Acesso restrito a professores e administradores para importar modelos GLB gratuitos,
          gerenciar animações e acompanhar tarefas.
        </p>

        {error && <div className="alert-box alert-error">{error}</div>}

        <form onSubmit={handleLogin}>
          <div className="form-group">
            <label htmlFor="admin-email">E-mail administrativo</label>
            <input
              id="admin-email"
              className="input"
              type="email"
              required
              value={loginEmail}
              onChange={(e) => setLoginEmail(e.target.value)}
            />
          </div>
          <div className="form-group">
            <label htmlFor="admin-pass">Senha (configurada em ADMIN_PASSWORD no .env)</label>
            <input
              id="admin-pass"
              className="input"
              type="password"
              required
              placeholder="Digite a senha administrativa"
              value={loginPassword}
              onChange={(e) => setLoginPassword(e.target.value)}
            />
          </div>
          <button type="submit" className="btn btn-primary" style={{ width: '100%' }}>
            Entrar no Painel
          </button>
        </form>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
      <div className="section-header">
        <div>
          <h1 className="section-title">Painel Administrativo — Desenho Vivo AR</h1>
          <p className="muted" style={{ margin: '0.25rem 0 0' }}>
            Autenticado como <strong>{adminEmail}</strong>
          </p>
        </div>
        <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap' }}>
          <button
            type="button"
            className="btn btn-accent btn-sm"
            disabled={busyId === 'seed'}
            onClick={handleSeedDemo}
          >
            <Sparkles size={16} />
            {busyId === 'seed' ? 'Criando exemplo...' : 'Criar Personagem Demo Completo'}
          </button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={loadAdminDashboard}>
            <RefreshCw size={15} />
            Atualizar
          </button>
          <button type="button" className="btn btn-secondary btn-sm" onClick={handleLogout}>
            <LogOut size={15} />
            Sair
          </button>
        </div>
      </div>

      {error && <div className="alert-box alert-error">{error}</div>}
      {feedback && <div className="alert-box alert-success">{feedback}</div>}

      {summary && (
        <div className="grid-3">
          <div className="card">
            <div className="muted" style={{ fontSize: '0.85rem' }}>
              Personagens Cadastrados
            </div>
            <div style={{ fontSize: '1.85rem', fontWeight: 800 }}>{summary.total_characters}</div>
            <div className="muted" style={{ fontSize: '0.82rem' }}>
              {summary.ready_characters_count} prontos para AR • {summary.waiting_for_model_count} aguardando GLB
            </div>
          </div>
          <div className="card">
            <div className="muted" style={{ fontSize: '0.85rem' }}>
              Projetos & Desenhos
            </div>
            <div style={{ fontSize: '1.85rem', fontWeight: 800 }}>
              {summary.total_projects} / {summary.total_drawings}
            </div>
            <div className="muted" style={{ fontSize: '0.82rem' }}>
              Erros de tarefas: {summary.failed_jobs_count}
            </div>
          </div>
          <div className="card">
            <div className="muted" style={{ fontSize: '0.85rem' }}>
              Custo Acumulado de APIs Externas
            </div>
            <div style={{ fontSize: '1.85rem', fontWeight: 800, color: '#16a34a' }}>
              US$ {summary.total_api_cost_usd.toFixed(2)}
            </div>
            <div className="muted" style={{ fontSize: '0.82rem' }}>
              Fase 1 operando 100% gratuita (ManualGLB / Híbrido)
            </div>
          </div>
        </div>
      )}

      <div className="tabs-bar">
        <button
          type="button"
          className={`tab-btn ${activeTab === 'characters' ? 'active' : ''}`}
          onClick={() => setActiveTab('characters')}
        >
          Desenhos, Importação GLB & Animações ({characters.length})
        </button>
        <button
          type="button"
          className={`tab-btn ${activeTab === 'projects' ? 'active' : ''}`}
          onClick={() => setActiveTab('projects')}
        >
          Projetos Escolares ({projects.length})
        </button>
        <button
          type="button"
          className={`tab-btn ${activeTab === 'jobs' ? 'active' : ''}`}
          onClick={() => setActiveTab('jobs')}
        >
          Tarefas & Retenção ({jobs.length})
        </button>
        <button
          type="button"
          className={`tab-btn ${activeTab === 'providers' ? 'active' : ''}`}
          onClick={() => setActiveTab('providers')}
        >
          Provedores 3D, Custos & Auditoria
        </button>
      </div>

      {activeTab === 'characters' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          <div className="alert-box alert-info" style={{ marginBottom: 0 }}>
            <strong>Fluxo gratuito MVP:</strong> baixe o recorte PNG do aluno, gere o modelo 3D gratuitamente no{' '}
            <a href="https://www.tripo3d.ai/" target="_blank" rel="noreferrer" style={{ textDecoration: 'underline' }}>
              Tripo Studio
            </a>{' '}
            ou{' '}
            <a href="https://www.meshy.ai/" target="_blank" rel="noreferrer" style={{ textDecoration: 'underline' }}>
              Meshy
            </a>
            , e clique em <strong>Importar .GLB</strong> abaixo — ou use <strong>Gerar GLB Híbrido Fiel</strong>{' '}
            para criar imediatamente o modelo tridimensional preservando 100% dos traços originais!
          </div>

          {characters.length === 0 ? (
            <div className="card">Nenhum desenho enviado até o momento.</div>
          ) : (
            characters.map((char) => (
              <div key={char.id} className="card" style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: '1rem' }}>
                  <div style={{ display: 'flex', gap: '1rem', alignItems: 'center', flexWrap: 'wrap' }}>
                    <img
                      src={char.drawing.segmented_url || char.drawing.original_url}
                      alt={char.name}
                      style={{
                        width: '88px',
                        height: '88px',
                        objectFit: 'contain',
                        borderRadius: '12px',
                        background: '#f1f5f9',
                        border: '1px solid #e2e8f0',
                      }}
                    />
                    <div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap' }}>
                        <strong style={{ fontSize: '1.12rem' }}>{char.name}</strong>
                        <StatusBadge state={char.status} />
                      </div>
                      <div className="muted" style={{ fontSize: '0.84rem', marginTop: '0.2rem' }}>
                        ID: <code>{char.id.slice(0, 8)}</code> • Resolução: {char.drawing.width}x{char.drawing.height}px •
                        Nitidez: {Math.round(char.drawing.quality_score * 100)}%
                      </div>
                      <div style={{ display: 'flex', gap: '0.6rem', marginTop: '0.5rem', flexWrap: 'wrap' }}>
                        <a
                          href={
                            char.drawing.ready_for_3d_url ||
                            char.drawing.segmented_url ||
                            char.drawing.original_url
                          }
                          download={`${char.name}_1024_3d_ready.png`}
                          className="btn btn-secondary btn-sm"
                        >
                          <Download size={14} /> Baixar PNG 1024×1024 (3D-Ready)
                        </a>
                        <button
                          type="button"
                          className="btn btn-secondary btn-sm"
                          onClick={() => setStudioChar(char)}
                        >
                          <Sliders size={14} /> Estúdio de Perspectiva & Partes ({char.drawing.articulated_parts.length})
                        </button>
                        <Link to={`/personagens/${char.id}`} className="btn btn-secondary btn-sm">
                          <ExternalLink size={14} /> Abrir Visualizador 3D
                        </Link>
                      </div>
                    </div>
                  </div>

                  <button
                    type="button"
                    className="btn btn-danger btn-sm"
                    onClick={async () => {
                      if (!window.confirm(`Excluir permanentemente o desenho e personagem "${char.name}"?`)) return;
                      await apiClient.deleteDrawing(char.drawing_id);
                      await loadAdminDashboard();
                    }}
                  >
                    <Trash2 size={15} /> Excluir
                  </button>
                </div>

                {/* Ações de modelo 3D, modo fallback 2.5D, morfologia e target MindAR */}
                <div
                  style={{
                    display: 'grid',
                    gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))',
                    gap: '0.85rem',
                    background: '#f8fafc',
                    padding: '0.95rem',
                    borderRadius: '12px',
                    border: '1px solid #e2e8f0',
                  }}
                >
                  <div>
                    <div style={{ fontWeight: 700, fontSize: '0.85rem', marginBottom: '0.4rem' }}>
                      Modelo 3D (.glb)
                    </div>
                    <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap' }}>
                      <label className="btn btn-primary btn-sm" style={{ cursor: 'pointer' }}>
                        <Upload size={14} />
                        {busyId === char.id ? 'Processando...' : 'Importar .GLB'}
                        <input
                          type="file"
                          accept=".glb,model/gltf-binary"
                          disabled={busyId === char.id}
                          style={{ display: 'none' }}
                          onChange={(e) => {
                            const f = e.target.files?.[0];
                            if (f) handleImportGLB(char.id, f);
                            e.target.value = '';
                          }}
                        />
                      </label>
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        disabled={busyId === char.id}
                        onClick={() => handleGenerateHybridGLB(char.id)}
                      >
                        <Box size={14} /> Gerar GLB Híbrido Fiel
                      </button>
                    </div>
                    {char.active_model && (
                      <div className="muted" style={{ fontSize: '0.78rem', marginTop: '0.35rem' }}>
                        Ativo: {char.active_model.validation_report.vertex_count} vértices,{' '}
                        {char.active_model.validation_report.face_count} faces, esqueleto:{' '}
                        {char.active_model.validation_report.has_skeleton ? 'Sim' : 'Procedural'}
                      </div>
                    )}
                  </div>

                  <div>
                    <div style={{ fontWeight: 700, fontSize: '0.85rem', marginBottom: '0.4rem' }}>
                      Alvo MindAR (.mind)
                    </div>
                    <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap' }}>
                      <button
                        type="button"
                        className="btn btn-emerald btn-sm"
                        disabled={busyId === char.id}
                        onClick={() => handleCompileTarget(char)}
                      >
                        <Cpu size={14} />
                        {char.has_mindar_target ? 'Recompilar .mind' : 'Compilar .mind'}
                      </button>
                      <label className="btn btn-secondary btn-sm" style={{ cursor: 'pointer' }}>
                        Enviar .mind
                        <input
                          type="file"
                          accept=".mind,application/octet-stream"
                          style={{ display: 'none' }}
                          onChange={(e) => {
                            const f = e.target.files?.[0];
                            if (f) handleUploadMindFile(char.id, f);
                            e.target.value = '';
                          }}
                        />
                      </label>
                    </div>
                    <div className="muted" style={{ fontSize: '0.78rem', marginTop: '0.35rem' }}>
                      Status: {char.has_mindar_target ? 'Arquivo .mind vinculado' : 'Pendente de compilação'}
                    </div>
                  </div>

                  <div>
                    <div style={{ fontWeight: 700, fontSize: '0.85rem', marginBottom: '0.4rem' }}>
                      Morfologia & Preservação Visual
                    </div>
                    <div style={{ display: 'flex', gap: '0.4rem' }}>
                      <select
                        className="select"
                        style={{ padding: '0.38rem 0.5rem', fontSize: '0.83rem' }}
                        value={char.morphology_profile}
                        onChange={async (e) => {
                          await apiClient.updateCharacter(char.id, {
                            morphology_profile: e.target.value as MorphologyProfile,
                          });
                          await loadAdminDashboard();
                        }}
                      >
                        <option value="humanoid">humanoid</option>
                        <option value="quadruped">quadruped</option>
                        <option value="winged">winged</option>
                        <option value="tentacle">tentacle</option>
                        <option value="floating">floating</option>
                        <option value="2.5d_puppet">2.5d_puppet</option>
                      </select>

                      <select
                        className="select"
                        style={{ padding: '0.38rem 0.5rem', fontSize: '0.83rem' }}
                        value={char.render_mode}
                        onChange={async (e) => {
                          await apiClient.updateCharacter(char.id, {
                            render_mode: e.target.value as RenderMode,
                          });
                          await loadAdminDashboard();
                        }}
                      >
                        <option value="3d_glb">Modo 3D GLB</option>
                        <option value="2.5d_fallback">Fallback 2.5D</option>
                      </select>
                    </div>
                  </div>
                </div>

                {/* Gerenciamento individual de animações habilitadas */}
                <div>
                  <div style={{ fontSize: '0.83rem', fontWeight: 700, marginBottom: '0.35rem' }}>
                    Animações compatíveis (clique para habilitar/desabilitar):
                  </div>
                  <div className="anim-chips">
                    {char.animations.map((anim) => (
                      <button
                        key={anim.id}
                        type="button"
                        className={`anim-chip ${anim.is_enabled ? 'active' : ''}`}
                        onClick={async () => {
                          await apiClient.toggleAnimation(char.id, anim.id, !anim.is_enabled);
                          await loadAdminDashboard();
                        }}
                      >
                        {anim.label} ({anim.is_enabled ? 'Ativa' : 'Oculta'})
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {activeTab === 'projects' && (
        <div className="grid-2">
          <form onSubmit={handleCreateProject} className="card">
            <h3 style={{ marginTop: 0 }}>Novo Projeto / Oficina Escolar</h3>
            <div className="form-group">
              <label htmlFor="proj-name">Nome do Projeto *</label>
              <input
                id="proj-name"
                className="input"
                required
                placeholder="Ex.: Feira de Ciências 2026"
                value={projName}
                onChange={(e) => setProjName(e.target.value)}
              />
            </div>
            <div className="form-group">
              <label htmlFor="proj-class">Turma / Série</label>
              <input
                id="proj-class"
                className="input"
                placeholder="Ex.: 5º Ano A"
                value={projClass}
                onChange={(e) => setProjClass(e.target.value)}
              />
            </div>
            <div className="form-group">
              <label htmlFor="proj-ret">Retenção automática dos desenhos (dias)</label>
              <input
                id="proj-ret"
                className="input"
                type="number"
                min={1}
                max={3650}
                value={projRetention}
                onChange={(e) => setProjRetention(Number(e.target.value))}
              />
            </div>
            <button type="submit" className="btn btn-primary">
              <FolderPlus size={17} /> Criar Projeto
            </button>
          </form>

          <div className="card">
            <h3 style={{ marginTop: 0 }}>Projetos Ativos</h3>
            {projects.map((p) => (
              <div
                key={p.id}
                style={{
                  padding: '0.75rem 0',
                  borderBottom: '1px solid #e2e8f0',
                }}
              >
                <strong>{p.name}</strong> {p.school_class ? `(${p.school_class})` : ''}
                <div className="muted" style={{ fontSize: '0.83rem' }}>
                  Retenção: {p.retention_days} dias • IA externa:{' '}
                  {p.external_ai_allowed ? 'Permitida' : 'Bloqueada (Privacidade Escolar)'}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {activeTab === 'jobs' && (
        <div className="card">
          <div className="section-header">
            <h3 style={{ margin: 0 }}>Fila de Tarefas e Erros de Processamento</h3>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={async () => {
                const res = await apiClient.runRetentionCleanup();
                setFeedback(`Política de retenção executada: ${res.removed_drawings} desenho(s) expirado(s) removido(s).`);
                await loadAdminDashboard();
              }}
            >
              Executar Limpeza de Retenção Expirada
            </button>
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.65rem' }}>
            {jobs.map((j) => (
              <div
                key={j.id}
                style={{
                  padding: '0.85rem',
                  borderRadius: '10px',
                  border: '1px solid #e2e8f0',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  flexWrap: 'wrap',
                  gap: '0.5rem',
                }}
              >
                <div>
                  <div style={{ fontWeight: 700, fontSize: '0.9rem' }}>
                    Tarefa #{j.id.slice(0, 8)} • Provedor: <code>{j.provider_name}</code>
                  </div>
                  <div className="muted" style={{ fontSize: '0.84rem' }}>
                    {j.current_step_detail}
                  </div>
                  {j.error_message && (
                    <div style={{ color: '#b91c1c', fontSize: '0.84rem', fontWeight: 600 }}>
                      Erro: {j.error_message}
                    </div>
                  )}
                </div>
                <StatusBadge state={j.state} />
              </div>
            ))}
          </div>
        </div>
      )}

      {activeTab === 'providers' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
          <div className="grid-3">
            {summary?.providers.map((prov) => (
              <div key={prov.provider_id} className="card">
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem' }}>
                  <strong>{prov.display_name}</strong>
                  <span
                    className={`status-badge ${prov.is_available ? 'status-ready' : 'status-waiting'}`}
                  >
                    {prov.status_label}
                  </span>
                </div>
                <p className="muted" style={{ fontSize: '0.86rem', marginBottom: 0 }}>
                  {prov.message}
                </p>
              </div>
            ))}
          </div>

          <div className="grid-2">
            <div className="card">
              <h3 style={{ marginTop: 0 }}>Registro de Consumo (api_usage)</h3>
              {apiUsage.length === 0 ? (
                <p className="muted">Nenhuma operação registrada ainda.</p>
              ) : (
                apiUsage.slice(0, 15).map((u) => (
                  <div
                    key={u.id}
                    style={{ fontSize: '0.84rem', padding: '0.45rem 0', borderBottom: '1px solid #f1f5f9' }}
                  >
                    <strong>{u.provider_name}</strong> • {u.operation} • US$ {u.estimated_cost_usd.toFixed(2)} (
                    {u.request_status})
                  </div>
                ))
              )}
            </div>

            <div className="card">
              <h3 style={{ marginTop: 0 }}>Auditoria Administrativa</h3>
              {auditLogs.slice(0, 15).map((log) => (
                <div
                  key={log.id}
                  style={{ fontSize: '0.84rem', padding: '0.45rem 0', borderBottom: '1px solid #f1f5f9' }}
                >
                  <code>{new Date(log.created_at).toLocaleString()}</code> — <strong>{log.action}</strong> em{' '}
                  {log.resource_type} ({log.actor_email})
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {studioChar && (
        <SegmentationStudioModal
          character={studioChar}
          onUpdated={loadAdminDashboard}
          onClose={() => setStudioChar(null)}
        />
      )}
    </div>
  );
};
