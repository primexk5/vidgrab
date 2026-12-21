import { useRouter } from 'expo-router';
import { useCallback, useState } from 'react';
import { Alert, Image, ScrollView, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Button } from '@/components/Button';
import { Card } from '@/components/Card';
import { EmptyState } from '@/components/EmptyState';
import { ErrorBanner } from '@/components/ErrorBanner';
import { GlassBackground } from '@/components/GlassBackground';
import { Icon } from '@/components/Icon';
import { PlatformBadge } from '@/components/PlatformBadge';
import { ProgressBar } from '@/components/ProgressBar';
import { ScreenHeader } from '@/components/ScreenHeader';
import { useThemeColors } from '@/hooks/useThemeColors';
import { openAppSettings } from '@/lib/device';
import { errorTitle } from '@/lib/errors';
import { formatBytes, formatDuration, formatSavedDate } from '@/lib/format';
import { useDownloadStore } from '@/store/downloadStore';
import type { ActiveDownload } from '@/types/download';

function statusHeadline(active: ActiveDownload): string {
  switch (active.status) {
    case 'queued':
    case 'preparing':
      return 'Preparing on server';
    case 'transferring':
      return 'Downloading to device';
    case 'paused':
      return 'Paused';
    case 'saving':
      return 'Saving to gallery';
    case 'completed':
      return 'Download complete';
    case 'failed':
      return 'Download failed';
    case 'cancelled':
      return 'Download cancelled';
    default:
      return 'Download';
  }
}

function progressTone(active: ActiveDownload): 'brand' | 'success' | 'danger' | 'muted' {
  if (active.status === 'completed') return 'success';
  if (active.status === 'failed') return 'danger';
  if (active.status === 'cancelled') return 'muted';
  return 'brand';
}

export default function DownloadScreen() {
  const router = useRouter();
  const { colors } = useThemeColors();
  const active = useDownloadStore((state) => state.active);
  const pause = useDownloadStore((state) => state.pause);
  const resume = useDownloadStore((state) => state.resume);
  const cancel = useDownloadStore((state) => state.cancel);
  const retry = useDownloadStore((state) => state.retry);
  const dismiss = useDownloadStore((state) => state.dismiss);
  const retrySaveToGallery = useDownloadStore((state) => state.retrySaveToGallery);
  const [pendingAction, setPendingAction] = useState<string | null>(null);

  const run = useCallback(async (name: string, action: () => Promise<void>) => {
    setPendingAction(name);
    try {
      await action();
    } finally {
      setPendingAction(null);
    }
  }, []);

  const handleRetry = useCallback(async () => {
    setPendingAction('retry');
    const started = await retry();
    setPendingAction(null);
    if (!started) {
      Alert.alert('Could not retry', 'Another download is already running. Finish or cancel it first.');
    }
  }, [retry]);

  const handleConfirmCancel = useCallback(() => {
    Alert.alert('Cancel download?', 'The transfer will stop and any partial file on your device will be deleted.', [
      { text: 'Keep downloading', style: 'cancel' },
      { text: 'Cancel download', style: 'destructive', onPress: () => void run('cancel', cancel) },
    ]);
  }, [cancel, run]);

  const handleSaveAgain = useCallback(async () => {
    setPendingAction('save');
    const saved = await retrySaveToGallery();
    setPendingAction(null);
    if (!saved) {
      Alert.alert(
        'Gallery access needed',
        'Allow VidGrab to access photos and media in Settings, then tap "Try saving again".',
        [
          { text: 'Not now', style: 'cancel' },
          { text: 'Open Settings', onPress: () => void openAppSettings() },
        ],
      );
    }
  }, [retrySaveToGallery]);

  const handleNewDownload = useCallback(() => {
    dismiss();
    router.navigate('/');
  }, [dismiss, router]);

  const isPaused = active?.status === 'paused';
  const isSaving = active?.status === 'saving';
  const isCompleted = active?.status === 'completed';
  const isFailed = active?.status === 'failed';
  const isCancelled = active?.status === 'cancelled';
  const isBusy =
    active?.status === 'queued' ||
    active?.status === 'preparing' ||
    active?.status === 'transferring' ||
    active?.status === 'paused' ||
    active?.status === 'saving';

  const percent = active ? Math.round(Math.max(0, Math.min(100, active.progress))) : 0;
  const showTransferBytes =
    active && active.phase === 'transferring' && (active.status === 'transferring' || active.status === 'paused');
  const formatSummary = active
    ? active.format.kind === 'audio'
      ? `MP3 · ${active.format.quality}`
      : `MP4 · ${active.format.quality}`
    : '';

  return (
    <GlassBackground>
      <SafeAreaView className="flex-1" edges={['top']}>
        <ScrollView
          className="flex-1"
          contentContainerClassName="px-5 pb-32 pt-4"
          showsVerticalScrollIndicator={false}
        >
          <ScreenHeader
            title="Download"
            subtitle="Track the current download. You can pause, resume or cancel it."
          />

          {!active ? (
            <EmptyState
              className="mt-10"
              icon="cloud-download-outline"
              title="Nothing downloading"
              message="Paste a link on the Home tab, pick a format, and your download will show up here."
              actionLabel="Go to Home"
              onAction={() => router.navigate('/')}
            />
          ) : (
            <>
              <Card variant="elevated" className="mt-5 p-5">
                <View className="flex-row items-center">
                  <View className="h-16 w-24 items-center justify-center overflow-hidden rounded-xl border border-white/50 bg-slate-900/10 dark:border-white/10 dark:bg-slate-950/60">
                    {active.thumbnail ? (
                      <Image source={{ uri: active.thumbnail }} className="h-full w-full" resizeMode="cover" />
                    ) : (
                      <Icon
                        name={active.format.kind === 'audio' ? 'musical-notes-outline' : 'videocam-outline'}
                        size={26}
                        color={colors.muted}
                      />
                    )}
                  </View>
                  <View className="ml-3.5 flex-1">
                    <Text
                      numberOfLines={2}
                      className="text-sm font-sans-semi leading-5 text-slate-900 dark:text-slate-50"
                    >
                      {active.title}
                    </Text>
                    <View className="mt-1.5 flex-row flex-wrap items-center gap-x-2 gap-y-1">
                      <PlatformBadge platform={active.platform} size="sm" />
                      <Text className="text-2xs font-sans-medium text-slate-500 dark:text-slate-400">
                        {formatSummary}
                        {active.duration > 0 ? ` · ${formatDuration(active.duration)}` : ''}
                      </Text>
                    </View>
                  </View>
                </View>

                <View className="mt-5">
                  <View className="flex-row items-end justify-between">
                    <View className="flex-1 pr-3">
                      <Text className="text-[15px] font-sans-bold text-slate-900 dark:text-white">
                        {statusHeadline(active)}
                      </Text>
                      <Text numberOfLines={2} className="mt-0.5 text-xs font-sans leading-4 text-slate-600 dark:text-slate-300">
                        {active.stage}
                      </Text>
                    </View>
                    <Text className="text-2xl font-sans-xbold text-slate-900 dark:text-white">{percent}%</Text>
                  </View>

                  <ProgressBar className="mt-3" progress={active.progress} tone={progressTone(active)} height="md" />

                  <View className="mt-2 flex-row items-center justify-between">
                    <Text className="text-2xs font-sans-medium text-slate-500 dark:text-slate-400">
                      {showTransferBytes
                        ? `${formatBytes(active.transferredBytes) || '0 B'}${
                            active.filesize ? ` of ${formatBytes(active.filesize)}` : ''
                          }`
                        : active.phase === 'preparing'
                          ? `Server preparation${active.serverProgress > 0 ? ` · ${Math.round(active.serverProgress)}%` : ''}`
                          : active.phase === 'saving'
                            ? 'Adding to your gallery'
                            : ''}
                    </Text>
                    {isPaused ? (
                      <Text className="text-2xs font-sans-semi uppercase tracking-wider text-brand-600 dark:text-brand-300">
                        Paused
                      </Text>
                    ) : null}
                  </View>
                </View>

                {isCompleted ? (
                  <View className="mt-5 flex-row items-center gap-3 rounded-input border border-emerald-500/30 bg-emerald-500/10 p-3 dark:border-emerald-400/25 dark:bg-emerald-500/15">
                    <Icon name="checkmark-circle" size={24} color={colors.success} />
                    <View className="flex-1">
                      <Text className="text-[13px] font-sans-semi text-emerald-700 dark:text-emerald-300">
                        {active.savedToGallery ? 'Saved to your gallery' : 'Saved inside VidGrab'}
                      </Text>
                      <Text numberOfLines={1} className="mt-0.5 text-2xs font-sans text-emerald-700/80 dark:text-emerald-200/80">
                        {active.fileName ?? 'Your file'}
                        {active.filesize ? ` · ${formatBytes(active.filesize)}` : ''}
                        {active.savedAt ? ` · ${formatSavedDate(active.savedAt)}` : ''}
                      </Text>
                    </View>
                  </View>
                ) : null}

                {!isCompleted && active.error ? (
                  <ErrorBanner
                    className="mt-4"
                    title={errorTitle(active.error.code)}
                    message={active.error.message}
                  />
                ) : null}

                {isCancelled && !active.error ? (
                  <View className="mt-4 rounded-input border border-white/50 bg-white/40 p-3 dark:border-white/10 dark:bg-white/5">
                    <Text className="text-xs font-sans leading-4 text-slate-600 dark:text-slate-300">
                      This download was cancelled. Retry to start a fresh job on the server.
                    </Text>
                  </View>
                ) : null}
              </Card>

              {isCompleted && !active.savedToGallery ? (
                <Card className="mt-4 p-5">
                  <Text className="text-sm font-sans-semi text-slate-800 dark:text-slate-100">
                    Add it to your gallery
                  </Text>
                  <Text className="mt-1 text-xs font-sans leading-4 text-slate-600 dark:text-slate-400">
                    {active.error?.message ??
                      'VidGrab needs permission to add this file to your photos and media library. The file is safe inside the app in the meantime.'}
                  </Text>
                  <View className="mt-4 flex-row gap-3">
                    <Button
                      label="Try saving again"
                      icon="images-outline"
                      variant="secondary"
                      size="md"
                      className="flex-1"
                      loading={pendingAction === 'save'}
                      onPress={() => void handleSaveAgain()}
                    />
                    <Button
                      label="Settings"
                      icon="settings-outline"
                      variant="outline"
                      size="md"
                      className="flex-1"
                      onPress={() => void openAppSettings()}
                    />
                  </View>
                </Card>
              ) : null}

              {isBusy ? (
                <View className="mt-4 flex-row gap-3">
                  {isPaused ? (
                    <Button
                      label="Resume"
                      icon="play"
                      variant="primary"
                      size="md"
                      className="flex-1"
                      loading={pendingAction === 'resume'}
                      disabled={pendingAction !== null}
                      onPress={() => void run('resume', resume)}
                    />
                  ) : (
                    <Button
                      label="Pause"
                      icon="pause"
                      variant="secondary"
                      size="md"
                      className="flex-1"
                      loading={pendingAction === 'pause'}
                      disabled={isSaving || pendingAction !== null}
                      onPress={() => void run('pause', pause)}
                    />
                  )}
                  <Button
                    label="Cancel"
                    icon="close"
                    variant="outline"
                    size="md"
                    className="flex-1"
                    loading={pendingAction === 'cancel'}
                    disabled={isSaving || pendingAction !== null}
                    onPress={handleConfirmCancel}
                  />
                </View>
              ) : null}

              {isCompleted ? (
                <View className="mt-4 gap-3">
                  <Button
                    label="View in History"
                    icon="time-outline"
                    variant="primary"
                    size="md"
                    onPress={() => router.navigate('/history')}
                  />
                  <Button
                    label="New download"
                    icon="add-circle-outline"
                    variant="secondary"
                    size="md"
                    onPress={handleNewDownload}
                  />
                </View>
              ) : null}

              {isFailed || isCancelled ? (
                <View className="mt-4 gap-3">
                  <Button
                    label="Retry download"
                    icon="refresh"
                    variant="primary"
                    size="md"
                    loading={pendingAction === 'retry'}
                    disabled={pendingAction !== null}
                    onPress={() => void handleRetry()}
                  />
                  <Button
                    label="New download"
                    icon="add-circle-outline"
                    variant="secondary"
                    size="md"
                    disabled={pendingAction !== null}
                    onPress={handleNewDownload}
                  />
                </View>
              ) : null}

              <Card variant="subtle" className="mt-6 flex-row items-start gap-2.5 p-4">
                <View className="mt-0.5">
                  <Icon name="information-circle-outline" size={16} color={colors.muted} />
                </View>
                <Text className="flex-1 text-xs font-sans leading-4 text-slate-600 dark:text-slate-400">
                  Files are prepared on the server, transferred to your device, then deleted from the server after one
                  hour. Keep VidGrab open while a large file finishes transferring.
                </Text>
              </Card>
            </>
          )}
        </ScrollView>
      </SafeAreaView>
    </GlassBackground>
  );
}
