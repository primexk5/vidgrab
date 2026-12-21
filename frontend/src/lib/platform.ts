import type { Platform } from '@/types/media';

export const PLATFORM_LABELS: Record<Platform, string> = {
  youtube: 'YouTube',
  facebook: 'Facebook',
  tiktok: 'TikTok',
  spotify: 'Spotify',
};

export const SUPPORTED_PLATFORMS: Platform[] = ['youtube', 'facebook', 'tiktok', 'spotify'];

const URL_PATTERN = /https?:\/\/[^\s<>"']+/i;
const TRAILING_PUNCTUATION = /[)\].,;!?'"]+$/;

/** Extract the first http(s) URL from arbitrary shared text. */
export function extractFirstUrl(text: string | null | undefined): string | null {
  if (!text) return null;
  const match = URL_PATTERN.exec(text);
  if (!match) return null;
  const cleaned = match[0].replace(TRAILING_PUNCTUATION, '');
  return cleaned.length > 0 ? cleaned : null;
}

/** Trim input and add https:// when the user pasted a bare domain. */
export function normalizeInputUrl(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  if (/^https?:\/\//i.test(trimmed)) return trimmed;
  if (/^[\w-]+(\.[\w-]+)+([/?#].*)?$/i.test(trimmed)) return `https://${trimmed}`;
  return trimmed;
}

export function getHostname(raw: string): string | null {
  const match = /^https?:\/\/([^/?#]+)/i.exec(raw.trim());
  if (!match) return null;
  const authority = match[1].split('@').pop() ?? '';
  const host = authority.split(':')[0].toLowerCase().replace(/\.$/, '');
  return host || null;
}

/** Client-side platform detection. The backend re-validates against its allow-list. */
export function detectPlatform(raw: string): Platform | null {
  const host = getHostname(raw);
  if (!host) return null;
  if (
    host === 'youtu.be' ||
    host === 'youtube.com' ||
    host.endsWith('.youtube.com') ||
    host === 'youtube-nocookie.com' ||
    host.endsWith('.youtube-nocookie.com')
  ) {
    return 'youtube';
  }
  if (host === 'fb.watch' || host === 'fb.com' || host === 'facebook.com' || host.endsWith('.facebook.com')) {
    return 'facebook';
  }
  if (host === 'tiktok.com' || host.endsWith('.tiktok.com')) {
    return 'tiktok';
  }
  if (
    host === 'open.spotify.com' ||
    host === 'play.spotify.com' ||
    host === 'spotify.link' ||
    host === 'www.spotify.link'
  ) {
    return 'spotify';
  }
  return null;
}
