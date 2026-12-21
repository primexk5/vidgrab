import { isAxiosError } from 'axios';

import type { ApiErrorPayload } from '@/types/media';

function asErrorPayload(value: unknown): ApiErrorPayload | null {
  if (value && typeof value === 'object' && typeof (value as { message?: unknown }).message === 'string') {
    const code = (value as { code?: unknown }).code;
    return {
      code: typeof code === 'string' && code.length > 0 ? code : 'request_failed',
      message: (value as { message: string }).message,
    };
  }
  return null;
}

/** Convert any thrown value (axios, network, JS) into a friendly API error payload. */
export function normalizeApiError(error: unknown): ApiErrorPayload {
  if (isAxiosError(error)) {
    const data = error.response?.data as { error?: Partial<ApiErrorPayload> } | undefined;
    if (data?.error?.message) {
      return {
        code: data.error.code ?? 'request_failed',
        message: data.error.message,
      };
    }
    if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT') {
      return {
        code: 'timeout',
        message: 'The server took too long to respond. Please try again.',
      };
    }
    if (!error.response) {
      return {
        code: 'network_error',
        message: "Can't reach the download server. Check your connection and the API URL, then try again.",
      };
    }
    if (error.response.status === 429) {
      return {
        code: 'rate_limited',
        message: 'Too many requests. Please wait a moment and try again.',
      };
    }
    return {
      code: 'request_failed',
      message: `The server returned an error (${error.response.status}). Please try again.`,
    };
  }
  const payload = asErrorPayload(error);
  if (payload) return payload;
  return { code: 'unexpected_error', message: 'Something went wrong. Please try again.' };
}

const ERROR_TITLES: Record<string, string> = {
  network_error: 'Connection problem',
  timeout: 'Request timed out',
  rate_limited: 'Too many requests',
  upstream_rate_limited: 'Platform limit reached',
  private_or_restricted: 'Private or restricted video',
  video_unavailable: 'Video unavailable',
  unsupported_platform: 'Unsupported link',
  unsupported_url: 'Unsupported link',
  invalid_url: 'Invalid link',
  invalid_format: 'Unsupported format',
  video_too_long: 'Video is too long',
  gallery_permission: 'Gallery access needed',
  file_expired: 'File expired',
  job_not_found: 'Download expired',
  job_not_ready: 'Still preparing',
  job_cancelled: 'Download cancelled',
  queue_unavailable: 'Server busy',
  download_failed: 'Download failed',
  transfer_failed: 'Transfer interrupted',
  no_match: 'No audio match found',
  upstream_forbidden: 'Download blocked by platform',
  upstream_bot_check: 'Server blocked by YouTube',
};

export function errorTitle(code: string): string {
  return ERROR_TITLES[code] ?? 'Something went wrong';
}

export function isCancelledError(error: unknown): boolean {
  if (!error) return false;
  const name = (error as { name?: string }).name ?? '';
  const message = error instanceof Error ? error.message : String(error);
  return name === 'AbortError' || /abort|cancel/i.test(message);
}
