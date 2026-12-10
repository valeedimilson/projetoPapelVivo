export type JobState =
  | 'UPLOADED'
  | 'PROCESSING_IMAGE'
  | 'SEGMENTING'
  | 'WAITING_FOR_MODEL'
  | 'VALIDATING_MODEL'
  | 'OPTIMIZING'
  | 'GENERATING_TARGET'
  | 'READY'
  | 'FAILED';

export type MorphologyProfile =
  | 'humanoid'
  | 'quadruped'
  | 'winged'
  | 'tentacle'
  | 'floating'
  | '2.5d_puppet';

export type RenderMode = '3d_glb' | '2.5d_fallback';

export type AnimationCode =
  | 'idle'
  | 'jump_out'
  | 'jump_back'
  | 'walk'
  | 'dance'
  | 'spin'
  | 'wave';

export interface ArticulatedPartSpec {
  part_id: string;
  semantic_label: string;
  display_name?: string | null;
  side?: string | null;
  bbox_norm: [number, number, number, number] | number[];
  pivot_norm: [number, number] | number[];
  z_layer: number;
}

export interface ArticulatedPartOut extends ArticulatedPartSpec {
  cutout_url: string | null;
}

export interface DrawingOut {
  id: string;
  project_id: string | null;
  title: string;
  author_nickname: string | null;
  original_filename: string;
  mime_type: string;
  file_size_bytes: number;
  width: number;
  height: number;
  quality_score: number;
  status: JobState;
  original_url: string;
  corrected_url: string | null;
  segmented_url: string | null;
  mask_url?: string | null;
  preview_url: string | null;
  ready_for_3d_url?: string | null;
  articulated_parts: ArticulatedPartOut[];
  segmentation_metadata: Record<string, unknown>;
  expires_at: string | null;
  created_at: string;
  latest_job_id: string | null;
  character_id: string | null;
}

export interface DrawingUploadResponse {
  drawing: DrawingOut;
  character_id: string;
  job_id: string;
}

export interface EmbeddedAnimationInfo {
  name: string;
  channels: number;
  duration_seconds: number;
}

export interface VisualPreservationReport {
  score: number;
  drawing_aspect_ratio?: number;
  model_aspect_ratio?: number;
  aspect_ratio_match: number;
  has_preserved_textures: boolean;
  recommend_2_5d_fallback: boolean;
  verdict: string;
  explanation: string;
}

export interface GLBValidationReport {
  asset_version?: string;
  generator?: string;
  file_size_bytes?: number;
  has_mesh?: boolean;
  mesh_count?: number;
  vertex_count?: number;
  face_count?: number;
  has_materials?: boolean;
  has_textures?: boolean;
  has_skeleton?: boolean;
  joint_count?: number;
  has_animations?: boolean;
  embedded_animations?: EmbeddedAnimationInfo[];
  bounding_box?: {
    min: number[];
    max: number[];
    dimensions: number[];
  };
  recommended_ar_scale?: number;
  mobile_performance_tier?: string;
  viewer_compatible?: boolean;
  visual_preservation?: VisualPreservationReport;
  warnings?: string[];
  error?: string;
}

export interface Model3DOut {
  id: string;
  character_id: string;
  provider: string;
  glb_url: string;
  optimized_glb_url: string | null;
  file_size_bytes: number;
  validation_report: GLBValidationReport;
  is_valid: boolean;
  created_at: string;
}

export interface AnimationOut {
  id: string;
  character_id: string;
  model_id: string | null;
  code: AnimationCode;
  label: string;
  source_type: 'embedded_clip' | 'procedural_transform';
  clip_name: string | null;
  compatible_morphologies: MorphologyProfile[];
  duration_seconds: number;
  is_enabled: boolean;
}

export interface CharacterOut {
  id: string;
  drawing_id: string;
  project_id: string | null;
  name: string;
  description: string | null;
  morphology_profile: MorphologyProfile;
  render_mode: RenderMode;
  status: JobState;
  visual_preservation_score: number | null;
  is_public_showcase: boolean;
  has_mindar_target: boolean;
  mindar_target_url: string | null;
  mindar_target_generated_at: string | null;
  drawing: DrawingOut;
  active_model: Model3DOut | null;
  animations: AnimationOut[];
  latest_job_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface ARTargetOut {
  character_id: string;
  character_name: string;
  has_target_file: boolean;
  mindar_target_url: string | null;
  reference_image_url: string;
  render_mode: RenderMode;
  morphology_profile: MorphologyProfile;
  glb_url: string | null;
  segmented_texture_url: string | null;
  articulated_parts: ArticulatedPartOut[];
  animations: AnimationOut[];
  generated_at: string | null;
}

export interface JobLogEntry {
  timestamp: string;
  state: JobState;
  detail: string;
}

export interface ProcessingJobOut {
  id: string;
  drawing_id: string;
  character_id: string | null;
  state: JobState;
  current_step_detail: string;
  provider_name: string;
  error_message: string | null;
  logs: JobLogEntry[];
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProviderStatusOut {
  provider_id: string;
  display_name: string;
  is_available: boolean;
  is_configured: boolean;
  requires_paid_api: boolean;
  privacy_policy_accepted: boolean;
  status_label: string;
  message: string;
}

export interface ProjectOut {
  id: string;
  name: string;
  description: string | null;
  school_class: string | null;
  access_code: string | null;
  retention_days: number;
  external_ai_allowed: boolean;
  allowed_providers: string[];
  created_at: string;
  updated_at: string;
}

export interface ApiUsageOut {
  id: string;
  project_id: string | null;
  job_id: string | null;
  provider_name: string;
  operation: string;
  credits_used: number;
  estimated_cost_usd: number;
  request_status: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface AdminAuditLogOut {
  id: string;
  actor_email: string;
  action: string;
  resource_type: string;
  resource_id: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface AdminSummaryOut {
  total_projects: number;
  total_drawings: number;
  total_characters: number;
  waiting_for_model_count: number;
  ready_characters_count: number;
  failed_jobs_count: number;
  total_api_cost_usd: number;
  providers: ProviderStatusOut[];
}
