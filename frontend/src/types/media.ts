export type Platform = 'youtube' | 'facebook' | 'tiktok' | 'spotify';
export type FormatKind = 'video' | 'audio';

export interface MediaFormat {
  id: string;
  kind: FormatKind;
  label: string;
  ext: string;
  quality: string;
  height: number | null;
  actual_height: number | null;
  bitrate: number | null;
  estimated_size: number | null;
  available: boolean;
  note: string | null;
}

export interface MediaInfo {
  url: string;
  platform: Platform;
  id: string;
  title: string;
  thumbnail: string | null;
  duration: number;
  uploader: string | null;
  view_count: number | null;
  formats: MediaFormat[];
}

export interface SelectedFormat {
  formatId: string;
  kind: FormatKind;
  label: string;
  ext: string;
  quality: string;
  height: number | null;
}

export interface ApiErrorPayload {
  code: string;
  message: string;
}

export type ServerJobState =
  | 'queued'
  | 'downloading'
  | 'processing'
  | 'completed'
  | 'failed'
  | 'cancelled'
  | 'expired';

export interface ServerJobStatus {
  job_id: string;
  status: ServerJobState;
  progress: number;
  stage: string;
  format_id: string;
  kind: string | null;
  title: string | null;
  filename: string | null;
  filesize: number | null;
  mime_type: string | null;
  error: ApiErrorPayload | null;
  created_at: number | null;
  completed_at: number | null;
  expires_at: number | null;
  download_url: string | null;
}

export interface CreateJobResponse {
  job_id: string;
  status: string;
}
