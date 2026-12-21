import { useAudioPlayer, useAudioPlayerStatus } from 'expo-audio';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useVideoPlayer, VideoView } from 'expo-video';
import { cssInterop } from 'nativewind';
import { useCallback } from 'react';
import { Alert, Image, Pressable, ScrollView, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { Card } from '@/components/Card';
import { EmptyState } from '@/components/EmptyState';
import { GlassBackground } from '@/components/GlassBackground';
import { Icon } from '@/components/Icon';
import { PlatformBadge } from '@/components/PlatformBadge';
import { ProgressBar } from '@/components/ProgressBar';
import { useThemeColors } from '@/hooks/useThemeColors';
import { fileExists, shareLocalFile } from '@/lib/device';
import { formatBytes, formatDuration } from '@/lib/format';
import { useHistoryStore } from '@/store/historyStore';
import type { HistoryEntry } from '@/types/download';

// VideoView is a native surface that NativeWind does not wrap by default,
// so register the className -> style mapping once at module load.
const StyledVideoView = cssInterop(VideoView, { className: 'style' });

function VideoPlayerPanel({ entry }: { entry: HistoryEntry }) {
  const player = useVideoPlayer(entry.fileUri, (instance) => {
    instance.loop = false;
    instance.play();
  });

  return (
    <View>
      <Card className="overflow-hidden p-1.5">
        <StyledVideoView
          player={player}
          className="aspect-video w-full overflow-hidden rounded-[20px] bg-black"
          contentFit="contain"
          nativeControls
          fullscreenOptions={{ enable: true }}
        />
      </Card>
      <Text className="mt-3 text-center text-xs font-sans text-slate-600 dark:text-slate-400">
        Use the player controls to pause, scrub or enter fullscreen.
      </Text>
    </View>
  );
}

function AudioPlayerPanel({ entry }: { entry: HistoryEntry }) {
  const { colors, isDark } = useThemeColors();
  const player = useAudioPlayer(entry.fileUri);
  const status = useAudioPlayerStatus(player);
  const duration = status.duration > 0 ? status.duration : entry.duration;
  const progress = duration > 0 ? (status.currentTime / duration) * 100 : 0;

  const togglePlayback = () => {
    if (status.playing) {
      player.pause();
      return;
    }
    if (status.didJustFinish) {
      void player.seekTo(0);
    }
    player.play();
  };

  return (
    <Card variant="elevated" className="p-6">
      <View className="items-center">
        <View
          className="h-56 w-56 items-center justify-center overflow-hidden rounded-card-lg border border-white/75 bg-brand-500/15 dark:border-white/15 dark:bg-slate-800/70"
          style={{
            shadowColor: '#444CE7',
            shadowOffset: { width: 0, height: 14 },
            shadowOpacity: isDark ? 0.35 : 0.18,
            shadowRadius: 24,
            elevation: 8,
          }}
        >
          {entry.thumbnail ? (
            <Image source={{ uri: entry.thumbnail }} className="h-full w-full" resizeMode="cover" />
          ) : (
            <Icon name="musical-notes" size={72} color={colors.brand} />
          )}
        </View>
        <Text
          numberOfLines={2}
          className="mt-5 text-center text-lg font-sans-bold leading-6 text-slate-900 dark:text-white"
        >
          {entry.title}
        </Text>
        <Text className="mt-1 text-xs font-sans-medium text-slate-500 dark:text-slate-400">
          MP3 · {entry.quality}
        </Text>
      </View>

      <View className="mt-8">
        <ProgressBar progress={progress} height="sm" />
        <View className="mt-2 flex-row justify-between">
          <Text className="text-2xs font-sans-medium text-slate-500 dark:text-slate-400">
            {formatDuration(status.currentTime)}
          </Text>
          <Text className="text-2xs font-sans-medium text-slate-500 dark:text-slate-400">
            {formatDuration(duration)}
          </Text>
        </View>
      </View>

      <View className="mt-6 flex-row items-center justify-center gap-6">
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Rewind 10 seconds"
          onPress={() => void player.seekTo(Math.max(0, player.currentTime - 10))}
          className="h-12 w-12 items-center justify-center rounded-full border border-white/75 bg-white/55 active:bg-white/80 dark:border-white/15 dark:bg-white/10 dark:active:bg-white/20"
        >
          <Icon name="play-back" size={22} color={colors.text} />
        </Pressable>

        <Pressable
          accessibilityRole="button"
          accessibilityLabel={status.playing ? 'Pause' : 'Play'}
          onPress={togglePlayback}
          className="h-16 w-16 items-center justify-center rounded-full border border-white/30 bg-brand-600 active:bg-brand-700 dark:bg-brand-500"
          style={{
            shadowColor: '#444CE7',
            shadowOffset: { width: 0, height: 8 },
            shadowOpacity: 0.4,
            shadowRadius: 16,
            elevation: 8,
          }}
        >
          <Icon name={status.playing ? 'pause' : 'play'} size={30} color="#FFFFFF" />
        </Pressable>

        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Forward 10 seconds"
          onPress={() => void player.seekTo(Math.min(duration || player.currentTime + 10, player.currentTime + 10))}
          className="h-12 w-12 items-center justify-center rounded-full border border-white/75 bg-white/55 active:bg-white/80 dark:border-white/15 dark:bg-white/10 dark:active:bg-white/20"
        >
          <Icon name="play-forward" size={22} color={colors.text} />
        </Pressable>
      </View>
    </Card>
  );
}

export default function PlayerScreen() {
  const router = useRouter();
  const { colors } = useThemeColors();
  const params = useLocalSearchParams<{ id?: string | string[] }>();
  const id = Array.isArray(params.id) ? params.id[0] : params.id;
  const entry = useHistoryStore((state) => state.entries.find((item) => item.id === id) ?? null);

  const close = useCallback(() => {
    if (router.canGoBack()) {
      router.back();
    } else {
      router.replace('/');
    }
  }, [router]);

  const handleShare = useCallback(async () => {
    if (!entry) return;
    try {
      await shareLocalFile(entry.fileUri, entry.kind, entry.title);
    } catch (error) {
      Alert.alert('Could not share', error instanceof Error ? error.message : 'Please try again.');
    }
  }, [entry]);

  const exists = entry ? fileExists(entry.fileUri) : false;

  return (
    <GlassBackground>
      <SafeAreaView className="flex-1" edges={['top', 'bottom']}>
        <View className="flex-row items-center justify-between px-5 py-3">
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Close player"
            onPress={close}
            className="h-10 w-10 items-center justify-center rounded-full border border-white/75 bg-white/60 active:bg-white/85 dark:border-white/15 dark:bg-white/10 dark:active:bg-white/20"
          >
            <Icon name="close" size={22} color={colors.text} />
          </Pressable>
          <Text className="text-base font-sans-semi text-slate-900 dark:text-white">Player</Text>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Share file"
            disabled={!entry || !exists}
            onPress={() => void handleShare()}
            className={`h-10 w-10 items-center justify-center rounded-full border border-white/75 bg-white/60 active:bg-white/85 dark:border-white/15 dark:bg-white/10 dark:active:bg-white/20 ${
              !entry || !exists ? 'opacity-40' : ''
            }`}
          >
            <Icon name="share-social-outline" size={20} color={colors.text} />
          </Pressable>
        </View>

        <ScrollView
          className="flex-1"
          contentContainerClassName="flex-grow px-5 pb-8 pt-2"
          showsVerticalScrollIndicator={false}
        >
          {!entry ? (
            <EmptyState
              className="mt-16"
              icon="alert-circle-outline"
              title="Download not found"
              message="This item is no longer in your history."
              actionLabel="Close"
              onAction={close}
            />
          ) : !exists ? (
            <EmptyState
              className="mt-16"
              icon="cloud-offline-outline"
              title="File missing"
              message="The file was removed from your device. Delete this entry from History and download it again."
              actionLabel="Close"
              onAction={close}
            />
          ) : (
            <>
              {entry.kind === 'video' ? <VideoPlayerPanel entry={entry} /> : <AudioPlayerPanel entry={entry} />}

              <Card className="mt-6 flex-row items-center justify-between px-4 py-3.5">
                <View className="flex-1 pr-3">
                  <Text
                    numberOfLines={2}
                    className="text-sm font-sans-semi text-slate-900 dark:text-white"
                  >
                    {entry.title}
                  </Text>
                  <Text className="mt-1 text-2xs font-sans-medium text-slate-500 dark:text-slate-400">
                    {entry.kind === 'video' ? 'MP4' : 'MP3'} · {entry.quality}
                    {entry.filesize > 0 ? ` · ${formatBytes(entry.filesize)}` : ''}
                  </Text>
                </View>
                <PlatformBadge platform={entry.platform} size="sm" />
              </Card>
            </>
          )}
        </ScrollView>
      </SafeAreaView>
    </GlassBackground>
  );
}
