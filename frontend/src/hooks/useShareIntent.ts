import { useRootNavigationState, useRouter } from 'expo-router';
import { useIncomingShare } from 'expo-sharing';
import { useEffect, useRef } from 'react';

import { detectPlatform, extractFirstUrl } from '@/lib/platform';
import { useShareStore } from '@/store/shareStore';

const NON_TEXT_SHARES = new Set(['file', 'image', 'video', 'audio']);

/**
 * Listens for links shared into the app from other apps (Android share sheet)
 * and hands the first supported URL to the Home screen.
 */
export function useShareIntent(enabled: boolean): void {
  const router = useRouter();
  const navigationState = useRootNavigationState();
  const { sharedPayloads, clearSharedPayloads } = useIncomingShare();
  const setPendingUrl = useShareStore((state) => state.setPendingUrl);
  const processedPayloads = useRef<unknown>(null);
  const navigationReady = Boolean(navigationState?.key);

  useEffect(() => {
    if (!enabled || !navigationReady || sharedPayloads.length === 0) return;
    if (processedPayloads.current === sharedPayloads) return;
    processedPayloads.current = sharedPayloads;

    let foundUrl: string | null = null;
    for (const payload of sharedPayloads) {
      if (payload.shareType && NON_TEXT_SHARES.has(payload.shareType)) continue;
      const candidate = extractFirstUrl(payload.value);
      if (candidate && detectPlatform(candidate)) {
        foundUrl = candidate;
        break;
      }
    }

    // Always clear so the same shared payload is not handled twice.
    clearSharedPayloads();

    if (foundUrl) {
      setPendingUrl(foundUrl);
      router.navigate('/');
    }
  }, [enabled, navigationReady, sharedPayloads, clearSharedPayloads, router, setPendingUrl]);
}
