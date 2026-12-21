import * as Clipboard from 'expo-clipboard';
import { useRouter } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Alert, Pressable, ScrollView, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { ErrorBanner } from '@/components/ErrorBanner';
import { FormatPicker } from '@/components/FormatPicker';
import { GlassBackground } from '@/components/GlassBackground';
import { Icon, type IconName } from '@/components/Icon';
import { Input } from '@/components/Input';
import { MetadataCard } from '@/components/MetadataCard';
import { PlatformBadge } from '@/components/PlatformBadge';
import { ThemeToggle } from '@/components/ThemeToggle';
import { useThemeColors } from '@/hooks/useThemeColors';
import { fetchMediaInfo } from '@/lib/api';
import { errorTitle, normalizeApiError } from '@/lib/errors';
import {
  detectPlatform,
  extractFirstUrl,
  normalizeInputUrl,
  SUPPORTED_PLATFORMS,
} from '@/lib/platform';
import { useDownloadStore } from '@/store/downloadStore';
import { useShareStore } from '@/store/shareStore';
import type { ApiErrorPayload, MediaInfo } from '@/types/media';

const STEPS: { icon: IconName; title: string; description: string }[] = [
  {
    icon: 'link-outline',
    title: 'Copy a video link',
    description: 'From YouTube, Facebook, TikTok or Spotify — or share it straight to VidGrab.',
  },
  {
    icon: 'options-outline',
    title: 'Pick format & quality',
    description: 'Choose MP4 in 360p, 720p or 1080p, or extract the audio as MP3.',
  },
  {
    icon: 'cloud-download-outline',
    title: 'Download & save',
    description: 'Track progress, pause or cancel, then find it in your gallery and History.',
  },
];

export default function HomeScreen() {
  const router = useRouter();
  const { colors } = useThemeColors();
  const startDownload = useDownloadStore((state) => state.startDownload);

  const [url, setUrl] = useState('');
  const [info, setInfo] = useState<MediaInfo | null>(null);
  const [selectedFormatId, setSelectedFormatId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<ApiErrorPayload | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const pendingUrl = useShareStore((state) => state.pendingUrl);
  const shareNonce = useShareStore((state) => state.nonce);
  const consumePendingUrl = useShareStore((state) => state.consumePendingUrl);
  const requestSeq = useRef(0);

  const loadInfo = useCallback(async (raw: string, options: { fromShare?: boolean } = {}) => {
    const normalized = normalizeInputUrl(raw);
    const platform = normalized ? detectPlatform(normalized) : null;
    if (!normalized || !platform) {
      setInfo(null);
      setSelectedFormatId(null);
      setError({
        code: 'unsupported_platform',
        message: 'Paste a YouTube, Facebook, TikTok or Spotify link, for example https://youtube.com/watch?v=…',
      });
      return;
    }

    if (options.fromShare) {
      setUrl(normalized);
      setNotice('Link received from the share sheet. Choose a format below.');
    } else {
      setNotice(null);
    }

    const seq = requestSeq.current + 1;
    requestSeq.current = seq;
    setLoading(true);
    setError(null);
    setInfo(null);
    setSelectedFormatId(null);

    try {
      const result = await fetchMediaInfo(normalized);
      if (seq !== requestSeq.current) return;
      setUrl(normalized);
      setInfo(result);
      const preferred =
        result.formats.find((format) => format.id === 'mp4-720' && format.available) ??
        result.formats.find((format) => format.available) ??
        result.formats[0] ??
        null;
      setSelectedFormatId(preferred?.id ?? null);
    } catch (err) {
      if (seq !== requestSeq.current) return;
      setError(normalizeApiError(err));
    } finally {
      if (seq === requestSeq.current) setLoading(false);
    }
  }, []);

  // Process links received from the Android share sheet.
  useEffect(() => {
    if (!pendingUrl) return;
    const sharedUrl = pendingUrl;
    consumePendingUrl();
    // Defer the fetch to the next tick so this effect only synchronizes with the share store.
    const timer = setTimeout(() => {
      void loadInfo(sharedUrl, { fromShare: true });
    }, 0);
    return () => clearTimeout(timer);
  }, [pendingUrl, shareNonce, consumePendingUrl, loadInfo]);

  const handlePaste = useCallback(async () => {
    try {
      const clipboard = await Clipboard.getStringAsync();
      const candidate = extractFirstUrl(clipboard) ?? normalizeInputUrl(clipboard);
      if (!candidate) {
        setError({ code: 'invalid_url', message: 'Your clipboard is empty. Copy a video link first.' });
        return;
      }
      setUrl(candidate);
      void loadInfo(candidate);
    } catch {
      setError({ code: 'clipboard_error', message: 'Could not read the clipboard. Paste the link manually.' });
    }
  }, [loadInfo]);

  const handleFetch = useCallback(() => {
    void loadInfo(url);
  }, [loadInfo, url]);

  const handleClearUrl = useCallback(() => {
    setUrl('');
    setError(null);
    setNotice(null);
  }, []);

  const selectedFormat = info?.formats.find((format) => format.id === selectedFormatId) ?? null;
  const detectedPlatform = url ? detectPlatform(normalizeInputUrl(url) ?? '') : null;

  const handleDownload = useCallback(async () => {
    if (!info || !selectedFormat || !selectedFormat.available) return;
    setStarting(true);
    setError(null);
    const started = await startDownload({
      url: info.url,
      platform: info.platform,
      title: info.title,
      thumbnail: info.thumbnail,
      duration: info.duration,
      format: {
        formatId: selectedFormat.id,
        kind: selectedFormat.kind,
        label: selectedFormat.label,
        ext: selectedFormat.ext,
        quality: selectedFormat.quality,
        height: selectedFormat.height,
      },
    });
    setStarting(false);

    if (started) {
      router.push('/download');
      return;
    }
    Alert.alert('Download in progress', 'Only one download can run at a time. Finish or cancel the current one first.', [
      { text: 'View download', onPress: () => router.push('/download') },
      { text: 'OK', style: 'cancel' },
    ]);
  }, [info, router, selectedFormat, startDownload]);

  return (
    <GlassBackground>
      <SafeAreaView className="flex-1" edges={['top']}>
        <ScrollView
          className="flex-1"
          contentContainerClassName="px-5 pb-32 pt-4"
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
        >
          <View className="mb-6 flex-row items-start justify-between">
            <View className="flex-1 pr-3">
              <Text className="text-[28px] font-sans-xbold leading-8 text-slate-900 dark:text-white">
                VidGrab
              </Text>
              <Text className="mt-1 text-sm font-sans leading-5 text-slate-600 dark:text-slate-300">
                Save videos and music from YouTube, Facebook, TikTok & Spotify.
              </Text>
            </View>
            <ThemeToggle />
          </View>

          <Card variant="elevated" className="p-5">
            <Input
              label="Video link"
              placeholder="https://youtube.com/watch?v=…"
              value={url}
              onChangeText={(text) => {
                setUrl(text);
                if (error) setError(null);
              }}
              autoCapitalize="none"
              autoCorrect={false}
              spellCheck={false}
              keyboardType="url"
              returnKeyType="search"
              onSubmitEditing={handleFetch}
              editable={!loading}
              right={
                url.length > 0 && !loading ? (
                  <Pressable
                    accessibilityRole="button"
                    accessibilityLabel="Clear link"
                    onPress={handleClearUrl}
                    className="ml-2 h-7 w-7 items-center justify-center rounded-full bg-slate-900/10 active:bg-slate-900/20 dark:bg-white/10 dark:active:bg-white/20"
                  >
                    <Icon name="close" size={14} color={colors.muted} />
                  </Pressable>
                ) : null
              }
              hint="Paste a link or use the Share menu in YouTube, Facebook, TikTok or Spotify."
            />
            <View className="mt-4 flex-row gap-3">
              <Button
                label="Paste"
                icon="clipboard-outline"
                variant="secondary"
                size="md"
                className="flex-1"
                disabled={loading}
                onPress={() => void handlePaste()}
              />
              <Button
                label="Fetch"
                icon="search-outline"
                variant="primary"
                size="md"
                className="flex-[1.4]"
                loading={loading}
                onPress={handleFetch}
              />
            </View>
            <View className="mt-4 flex-row flex-wrap items-center gap-2">
              <Text className="text-2xs font-sans-semi uppercase tracking-wider text-slate-500 dark:text-slate-400">
                Works with
              </Text>
              {SUPPORTED_PLATFORMS.map((platform) => {
                const highlighted = info?.platform === platform || (!info && detectedPlatform === platform);
                return (
                  <PlatformBadge
                    key={platform}
                    platform={platform}
                    size="sm"
                    className={highlighted ? '' : 'opacity-45'}
                  />
                );
              })}
            </View>
          </Card>

          {notice ? (
            <Card variant="subtle" className="mt-4 flex-row items-center gap-2.5 px-4 py-3">
              <Icon name="share-social-outline" size={16} color={colors.brand} />
              <Text className="flex-1 text-xs font-sans-medium leading-4 text-brand-700 dark:text-brand-200">
                {notice}
              </Text>
            </Card>
          ) : null}

          {error ? (
            <ErrorBanner
              className="mt-4"
              title={errorTitle(error.code)}
              message={error.message}
            />
          ) : null}

          {loading ? (
            <Card className="mt-4 items-center p-7">
              <ActivityIndicator size="large" color={colors.brand} />
              <Text className="mt-3 text-sm font-sans-medium text-slate-600 dark:text-slate-300">
                Fetching video details…
              </Text>
            </Card>
          ) : null}

          {info && !loading ? (
            <View className="mt-4">
              <MetadataCard info={info} />

              <Card className="mt-4 p-5">
                <Text className="mb-3 text-sm font-sans-semi text-slate-800 dark:text-slate-100">
                  Format & quality
                </Text>
                <FormatPicker
                  formats={info.formats}
                  selectedId={selectedFormatId ?? ''}
                  onSelect={setSelectedFormatId}
                />
              </Card>

              <View className="mt-4">
                <Button
                  label={
                    selectedFormat
                      ? `Download ${selectedFormat.kind === 'audio' ? 'MP3' : selectedFormat.label}`
                      : 'Choose a format'
                  }
                  icon="download-outline"
                  loading={starting}
                  disabled={!selectedFormat || !selectedFormat.available || starting}
                  onPress={() => void handleDownload()}
                />
              </View>

              {selectedFormat?.kind === 'video' &&
              selectedFormat.height &&
              selectedFormat.actual_height &&
              selectedFormat.actual_height < selectedFormat.height ? (
                <Text className="mt-2 text-center text-xs font-sans leading-4 text-slate-500 dark:text-slate-400">
                  This source provides up to {selectedFormat.actual_height}p. Your file will be downloaded at the best
                  available quality.
                </Text>
              ) : null}
            </View>
          ) : null}

          {!info && !loading ? (
            <Card className="mt-4 p-5">
              <Text className="text-sm font-sans-semi text-slate-800 dark:text-slate-100">How it works</Text>
              <View className="mt-4 gap-4">
                {STEPS.map((step, index) => (
                  <View key={step.title} className="flex-row items-start gap-3">
                    <View className="h-9 w-9 items-center justify-center rounded-full border border-brand-500/25 bg-brand-500/12 dark:border-brand-400/25 dark:bg-brand-400/15">
                      <Icon name={step.icon} size={17} color={colors.brand} />
                    </View>
                    <View className="flex-1">
                      <Text className="text-[13px] font-sans-semi text-slate-800 dark:text-slate-100">
                        {index + 1}. {step.title}
                      </Text>
                      <Text className="mt-0.5 text-xs font-sans leading-4 text-slate-600 dark:text-slate-400">
                        {step.description}
                      </Text>
                    </View>
                  </View>
                ))}
              </View>
              <View className="mt-5 flex-row items-start gap-2 rounded-chip border border-white/60 bg-white/40 p-3 dark:border-white/10 dark:bg-white/5">
                <View className="mt-0.5">
                  <Icon name="shield-checkmark-outline" size={15} color={colors.muted} />
                </View>
                <Text className="flex-1 text-xs font-sans leading-4 text-slate-600 dark:text-slate-400">
                  Only public YouTube, Facebook, TikTok and Spotify links are supported. Spotify tracks are downloaded as MP3. Downloaded files are removed from the
                  server one hour after they are prepared.
                </Text>
              </View>
            </Card>
          ) : null}
        </ScrollView>
      </SafeAreaView>
    </GlassBackground>
  );
}
