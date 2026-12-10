import type {
  ARTargetOut,
  AdminAuditLogOut,
  AdminSummaryOut,
  AnimationOut,
  ApiUsageOut,
  ArticulatedPartSpec,
  CharacterOut,
  DrawingOut,
  DrawingUploadResponse,
  MorphologyProfile,
  ProcessingJobOut,
  ProjectOut,
  ProviderStatusOut,
  RenderMode,
} from '../types/api';

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) || '/api';
const ADMIN_TOKEN_KEY = 'desenhovivo_admin_jwt';

export function getStoredAdminToken(): string | null {
  return localStorage.getItem(ADMIN_TOKEN_KEY);
}

export function setStoredAdminToken(token: string | null): void {
  if (token) {
    localStorage.setItem(ADMIN_TOKEN_KEY, token);
  } else {
    localStorage.removeItem(ADMIN_TOKEN_KEY);
  }
}

export function resolveApiUrl(urlOrPath: string): string {
  if (!urlOrPath) return '';
  if (urlOrPath.startsWith('http://') || urlOrPath.startsWith('https://') || urlOrPath.startsWith('blob:')) {
    return urlOrPath;
  }
  return urlOrPath;
}

async function requestJson<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredAdminToken();
  const headers = new Headers(options.headers || {});
  if (!(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (!response.ok) {
    let errorDetail = `Erro HTTP ${response.status}`;
    try {
      const errBody = await response.json();
      if (typeof errBody?.detail === 'string') {
        errorDetail = errBody.detail;
      } else if (Array.isArray(errBody?.detail)) {
        errorDetail = errBody.detail.map((item: { msg?: string }) => item.msg || '').join('; ');
      }
    } catch {
      // ignora erro de parse JSON
    }
    throw new Error(errorDetail);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export const apiClient = {
  apiBase: API_BASE,

  async login(email: string, password: string): Promise<{ access_token: string; email: string; role: string }> {
    const res = await requestJson<{ access_token: string; email: string; role: string }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    });
    setStoredAdminToken(res.access_token);
    return res;
  },

  async getMe(): Promise<{ id: string; email: string; role: string }> {
    return requestJson('/auth/me');
  },

  async uploadDrawing(params: {
    file?: File;
    reuseDrawingId?: string;
    title: string;
    characterName: string;
    authorNickname?: string;
    morphologyProfile: MorphologyProfile;
  }): Promise<DrawingUploadResponse> {
    const form = new FormData();
    form.append('title', params.title);
    form.append('character_name', params.characterName);
    form.append('morphology_profile', params.morphologyProfile);
    if (params.authorNickname) {
      form.append('author_nickname', params.authorNickname);
    }
    if (params.reuseDrawingId) {
      form.append('reuse_drawing_id', params.reuseDrawingId);
    }
    if (params.file) {
      form.append('file', params.file);
    }
    return requestJson('/drawings', { method: 'POST', body: form });
  },

  async listDrawings(): Promise<DrawingOut[]> {
    return requestJson('/drawings');
  },

  async deleteDrawing(drawingId: string): Promise<void> {
    return requestJson(`/drawings/${drawingId}`, { method: 'DELETE' });
  },

  async reprocessDrawing(
    drawingId: string,
    payload: {
      perspective_corners_norm?: number[][];
      bg_sensitivity?: number;
      morphology_profile?: MorphologyProfile;
      articulated_parts?: ArticulatedPartSpec[];
    }
  ): Promise<DrawingOut> {
    return requestJson(`/drawings/${drawingId}/reprocess`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async activate25DFallback(characterId: string): Promise<CharacterOut> {
    return requestJson(`/characters/${characterId}/activate-25d-fallback`, {
      method: 'POST',
    });
  },

  async listCharacters(params?: { showcaseOnly?: boolean; ids?: string[] }): Promise<CharacterOut[]> {
    const query = new URLSearchParams();
    if (params?.showcaseOnly) query.set('showcase_only', 'true');
    if (params?.ids && params.ids.length > 0) query.set('ids', params.ids.join(','));
    const qs = query.toString();
    return requestJson(`/characters${qs ? `?${qs}` : ''}`);
  },

  async getCharacter(characterId: string): Promise<CharacterOut> {
    return requestJson(`/characters/${characterId}`);
  },

  async updateCharacter(
    characterId: string,
    payload: {
      name?: string;
      description?: string;
      morphology_profile?: MorphologyProfile;
      render_mode?: RenderMode;
      visual_preservation_score?: number;
      is_public_showcase?: boolean;
    }
  ): Promise<CharacterOut> {
    return requestJson(`/characters/${characterId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },

  async importCharacterGLB(characterId: string, file: File, visualScore?: number): Promise<CharacterOut> {
    const form = new FormData();
    form.append('file', file);
    form.append('provider', 'manual_glb');
    if (visualScore !== undefined) {
      form.append('visual_preservation_score', String(visualScore));
    }
    return requestJson(`/characters/${characterId}/model`, {
      method: 'POST',
      body: form,
    });
  },

  async generateHybridGLB(characterId: string): Promise<CharacterOut> {
    return requestJson(`/characters/${characterId}/generate-hybrid-glb`, {
      method: 'POST',
    });
  },

  async getCharacterAnimations(characterId: string, enabledOnly = true): Promise<AnimationOut[]> {
    return requestJson(`/characters/${characterId}/animations?enabled_only=${enabledOnly}`);
  },

  async toggleAnimation(characterId: string, animationId: string, isEnabled: boolean): Promise<AnimationOut> {
    return requestJson(`/characters/${characterId}/animations/${animationId}`, {
      method: 'PATCH',
      body: JSON.stringify({ is_enabled: isEnabled }),
    });
  },

  async getARTarget(characterId: string): Promise<ARTargetOut> {
    return requestJson(`/characters/${characterId}/ar-target`);
  },

  async uploadARTarget(characterId: string, mindFileOrBlob: Blob, filename = 'target.mind'): Promise<ARTargetOut> {
    const form = new FormData();
    form.append('file', mindFileOrBlob, filename);
    return requestJson(`/characters/${characterId}/ar-target`, {
      method: 'POST',
      body: form,
    });
  },

  async getJob(jobId: string): Promise<ProcessingJobOut> {
    return requestJson(`/jobs/${jobId}`);
  },

  async listJobs(): Promise<ProcessingJobOut[]> {
    return requestJson('/jobs');
  },

  async getAdminSummary(): Promise<AdminSummaryOut> {
    return requestJson('/admin/summary');
  },

  async listProjects(): Promise<ProjectOut[]> {
    return requestJson('/admin/projects');
  },

  async createProject(payload: {
    name: string;
    description?: string;
    school_class?: string;
    access_code?: string;
    retention_days?: number;
  }): Promise<ProjectOut> {
    return requestJson('/admin/projects', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async listProviders(): Promise<ProviderStatusOut[]> {
    return requestJson('/admin/providers');
  },

  async listApiUsage(): Promise<ApiUsageOut[]> {
    return requestJson('/admin/api-usage');
  },

  async listAuditLogs(): Promise<AdminAuditLogOut[]> {
    return requestJson('/admin/audit-logs');
  },

  async runRetentionCleanup(): Promise<{ removed_drawings: number; executed_at: string }> {
    return requestJson('/admin/retention/cleanup', { method: 'POST' });
  },

  async seedDemoCharacter(): Promise<CharacterOut> {
    return requestJson('/admin/seed-demo', { method: 'POST' });
  },
};
