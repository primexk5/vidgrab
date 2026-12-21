import { create } from 'axios';

import { API_BASE_URL } from '@/config';
import type { CreateJobResponse, MediaInfo, ServerJobStatus } from '@/types/media';

export const api = create({
  baseURL: API_BASE_URL,
  // /info on the Render free instance can wait for a cold start plus yt-dlp retries.
  timeout: 120_000,
  headers: {
    'Content-Type': 'application/json',
    Accept: 'application/json',
  },
});

export async function fetchMediaInfo(url: string): Promise<MediaInfo> {
  const { data } = await api.post<MediaInfo>('/info', { url });
  return data;
}

export async function createDownloadJob(url: string, formatId: string): Promise<CreateJobResponse> {
  const { data } = await api.post<CreateJobResponse>('/download', { url, format_id: formatId });
  return data;
}

export async function fetchJobStatus(jobId: string): Promise<ServerJobStatus> {
  const { data } = await api.get<ServerJobStatus>(`/status/${jobId}`);
  return data;
}

export async function cancelDownloadJob(jobId: string): Promise<void> {
  await api.delete(`/download/${jobId}`);
}

/** URL used by the native download task. Kept on the configured API host. */
export function getDownloadFileUrl(jobId: string): string {
  return `${API_BASE_URL}/file/${jobId}`;
}
