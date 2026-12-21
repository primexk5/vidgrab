import type { ApiErrorPayload, FormatKind, Platform, SelectedFormat } from './media';

export type DownloadStatus =
  | 'queued'
  | 'preparing'
  | 'transferring'
  | 'paused'
  | 'saving'
  | 'completed'
  | 'failed'
  | 'cancelled';

export type DownloadPhase = 'preparing' | 'transferring' | 'saving';

export interface ActiveDownload {
  /** Local id that stays stable for the lifetime of the active download. */
  id: string;
  jobId: string | null;
  url: string;
  platform: Platform;
  title: string;
  thumbnail: string | null;
  duration: number;
  format: SelectedFormat;
  status: DownloadStatus;
  phase: DownloadPhase;
  /** Overall progress 0-100 (server preparation + device transfer + saving). */
  progress: number;
  serverProgress: number;
  transferProgress: number;
  transferredBytes: number | null;
  stage: string;
  error: ApiErrorPayload | null;
  fileUri: string | null;
  fileName: string | null;
  filesize: number | null;
  savedToGallery: boolean;
  assetId: string | null;
  savedAt: number | null;
  createdAt: number;
}

export interface HistoryEntry {
  /** Server job id, unique per download. */
  id: string;
  url: string;
  platform: Platform;
  title: string;
  thumbnail: string | null;
  duration: number;
  formatId: string;
  kind: FormatKind;
  quality: string;
  ext: string;
  fileUri: string;
  fileName: string;
  filesize: number;
  savedAt: number;
  assetId: string | null;
  savedToGallery: boolean;
}

export interface StartDownloadInput {
  url: string;
  platform: Platform;
  title: string;
  thumbnail: string | null;
  duration: number;
  format: SelectedFormat;
}

export const ACTIVE_DOWNLOAD_STATUSES: DownloadStatus[] = [
  'queued',
  'preparing',
  'transferring',
  'paused',
  'saving',
];

export function isDownloadActive(status: DownloadStatus): boolean {
  return status === 'preparing' || status === 'transferring' || status === 'saving';
}
