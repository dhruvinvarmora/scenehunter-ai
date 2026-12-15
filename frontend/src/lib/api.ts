export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export function mediaUrl(path?: string | null): string {
  if (!path) return "";
  if (path.startsWith("http")) return path;
  return `${API_BASE}${path}`;
}

export async function apiFetch<T>(
  path: string,
  options?: RequestInit
): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    cache: "no-store",
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `Request failed (${res.status})`);
  }
  return data as T;
}

export interface Character {
  id: number;
  name: string;
  slug: string;
  reference_image_path: string;
  reference_url: string;
  created_at: string;
}

export interface Appearance {
  id: number;
  character_id: number;
  character_name: string;
  character_slug: string;
  video_id: number;
  show_name: string;
  episode_number: string;
  episode_title: string;
  episode_slug: string;
  scene_id: string;
  second_offset: number;
  timestamp_hms: string;
  confidence: number;
  clip_url: string;
  frame_url: string;
  clip_path: string;
  frame_path: string;
}

export interface YouTubeResult {
  id: string;
  title: string;
  channel: string;
  thumbnail: string;
  duration_sec: number;
  duration_text: string;
  definition?: string;
  published_at: string;
  episode_number: number | null;
  url: string;
}

export interface QueueItem {
  id: number;
  job_id?: number;
  episode_number: number;
  episode_title: string;
  source_path: string | null;
  source_url: string | null;
  delete_after_scan?: boolean;
  status: "pending" | "processing" | "completed" | "failed" | "skipped";
  stage?: string;
  progress_pct: number;
  seconds_matched: number;
  video_id?: number | null;
  clips_extracted?: number;
  images_extracted?: number;
  scenes_detected?: number;
  sort_order?: number;
  error_message: string | null;
  started_at?: string | null;
  completed_at?: string | null;
}

export interface QueueJob {
  id: number;
  show_name: string;
  character_id: number;
  character_name?: string;
  character_slug?: string;
  character_reference_url?: string;
  start_episode: number;
  end_episode: number;
  status: string;
  current_episode: number | null;
  total_episodes: number;
  completed_episodes: number;
  pending_episodes: number;
  failed_episodes: number;
  skipped_episodes?: number;
  processing_percentage: number;
  pause_requested_at?: string | null;
  paused_at?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  created_at: string;
  items: QueueItem[];
}

export interface LiveProcessingSnapshot {
  queue_state: "running" | "pausing" | "paused";
  pause_requested_at?: string | null;
  queue_pause_reason?: string | null;
  current_show: string | null;
  current_episode: number | null;
  current_stage: string;
  active_stage: string;
  active_item?: QueueItem | null;
  total_episodes_queued: number;
  completed_episodes: number;
  failed_episodes: number;
  skipped_episodes?: number;
  pending_episodes?: number;
  avg_episode_sec?: number | null;
  eta_sec?: number | null;
  clips_extracted: number;
  images_extracted: number;
  processing_percentage: number;
  queues: QueueJob[];
}

export interface EpisodeDetailFrame {
  url: string;
  filename: string;
  exists: boolean;
  is_best: boolean;
}

export interface EpisodeDetailFinding {
  id: number;
  character_id: number;
  character_name: string;
  character_slug: string;
  scene_id: string;
  second_offset: number;
  timestamp_hms: string;
  confidence: number;
  bbox: number[];
  clip_url: string;
  clip_exists: boolean;
  frame_url: string;
  frame_exists: boolean;
  all_frames: EpisodeDetailFrame[];
}

export interface EpisodeDetailResponse {
  job: {
    id: number;
    show_name: string;
    character_id: number;
    character_name: string;
    character_slug: string;
    character_reference_url: string;
    status: string;
  };
  item: QueueItem & { processing_duration_sec?: number | null };
  video: {
    id: number;
    episode_slug: string;
    duration_sec: number;
    fps: number;
    width: number;
    height: number;
    scanned_at: string;
  } | null;
  summary: {
    total_findings: number;
    total_clips: number;
    clips_available_on_disk: number;
    total_screenshots: number;
    screenshots_available_on_disk: number;
    avg_confidence: number;
    max_confidence: number;
    other_characters_matched_count: number;
    scenes_matched: Array<{
      scene_id: string;
      count: number;
      first_timestamp_hms: string;
      last_timestamp_hms: string;
      max_confidence: number;
    }>;
    character_breakdown: Array<{
      character_id: number;
      character_name: string;
      character_slug: string;
      reference_url: string;
      matched_seconds: number;
      avg_confidence: number;
      max_confidence: number;
      is_job_target: boolean;
    }>;
  };
  findings: EpisodeDetailFinding[];
}

export interface VideoEpisode {
  id: number;
  source_path: string;
  show_name: string;
  episode_number: string;
  episode_title: string;
  episode_slug: string;
  fps: number;
  duration_sec: number;
  width: number;
  height: number;
  scanned_at: string;
  clips_count: number;
  screenshots_count: number;
  characters: string[];
}

export interface DriveUploadRecord {
  id: number;
  project_name: string;
  character_slug: string;
  episode_number: number;
  media_type: "clip" | "screenshot";
  filename: string;
  file_size_bytes: number;
  status: string;
  retry_count: number;
  error_message: string | null;
  drive_file_id: string | null;
}

export interface DriveStatus {
  shared_root: string;
  is_shared_drive: boolean;
  db_path: string;
  library_dir: string;
  inbox_dir: string;
  oauth_configured?: boolean;
  connected?: boolean;
  account_email?: string | null;
  account_name?: string | null;
  permission_scope?: string;
  connection_verified?: boolean;
  startup_state?: string;
  startup_message?: string;
  last_sync_at?: string | null;
  destination_folder?: string;
  app_root_folder_id?: string | null;
  uploads_paused?: boolean;
  active_upload?: {
    id: number;
    filename: string;
    character_slug: string;
    episode_number: number;
    media_type: "clip" | "screenshot";
    file_size_bytes: number;
    retry_count: number;
  } | null;
  reconciliation?: {
    last_completed_episode?: number;
    next_pending_episode?: number;
    interrupted_episodes?: number[];
    recovered_from_cloud?: number[];
    completed_count?: number;
  };
  uploads?: {
    pending: number;
    active: number;
    completed: number;
    failed: number;
    total_clips_uploaded: number;
    total_screenshots_uploaded: number;
    total_uploaded_bytes?: number;
    items: DriveUploadRecord[];
  };
  checkpoints: Array<{
    file: string;
    show_name: string;
    character_slug: string;
    last_completed_episode: number | null;
    next_pending_episode: number | null;
    completed_count: number;
    failed_count: number;
    updated_at: string | null;
  }>;
}

export interface SystemInfo {
  cpu: {
    model: string;
    logical_cores: number;
    usage_pct: number | null;
    architecture: string;
    os: string;
  };
  ram: {
    total_bytes: number;
    available_bytes: number;
    used_bytes: number;
    usage_pct: number;
  };
  gpu: {
    available: boolean;
    model: string | null;
    vendor: string | null;
    vram_total_mb: number | null;
    utilization_pct: number | null;
    active_provider: string;
    providers: string[];
  };
  storage: {
    root: string;
    total_bytes: number;
    used_bytes: number;
    free_bytes: number;
    library_bytes: number;
    downloads_bytes: number;
    compilations_bytes: number;
    references_bytes: number;
  };
  software: {
    python_version: string;
    onnxruntime_version: string;
    opencv_version: string;
    ffmpeg_available: boolean;
    ffmpeg_version: string | null;
    active_model: string;
    cuda_available: boolean;
    active_provider: string;
  };
  recommendations: Array<{
    category: string;
    level: string;
    message: string;
  }>;
}

export interface ActivityLog {
  id: string;
  level: "info" | "success" | "warning" | "error";
  timestamp: string | null;
  episode: string;
  character: string;
  job_id: number | null;
  description: string;
  details: string;
}

export interface DownloadedVideo {
  id: string;
  title?: string;
  channel?: string;
  webpage_url?: string;
  file_path: string;
  filename: string;
  size_bytes: number;
  download_url: string;
}

export interface GlobalSearchResponse {
  characters: Character[];
  episodes: VideoEpisode[];
  appearances: Appearance[];
  downloads: DownloadedVideo[];
  compilations: Compilation[];
}

export interface Compilation {
  id: number;
  title: string;
  format: string;
  aspect_mode: string;
  clip_ids: number[];
  duration_sec: number;
  status: "draft" | "approved" | "published";
  video_url: string;
  publish_logs: Array<{
    id: number;
    platform: string;
    status: string;
    post_id: string | null;
    error_message: string | null;
    published_at: string;
  }>;
}
