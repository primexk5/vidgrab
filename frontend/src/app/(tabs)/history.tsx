import { useRouter } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, Alert, FlatList, Pressable, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { EmptyState } from '@/components/EmptyState';
import { GlassBackground } from '@/components/GlassBackground';
import { HistoryItem } from '@/components/HistoryItem';
import { ScreenHeader } from '@/components/ScreenHeader';
import { useThemeColors } from '@/hooks/useThemeColors';
import {
  deleteLocalFile,
  fileExists,
  openAppSettings,
  removeGalleryAsset,
  saveToGallery,
  shareLocalFile,
} from '@/lib/device';
import { useHistoryStore } from '@/store/historyStore';
import type { HistoryEntry } from '@/types/download';

export default function HistoryScreen() {
  const router = useRouter();
  const { colors } = useThemeColors();
  const entries = useHistoryStore((state) => state.entries);
  const hydrated = useHistoryStore((state) => state.hydrated);
  const removeEntry = useHistoryStore((state) => state.removeEntry);
  const clear = useHistoryStore((state) => state.clear);
  const markSavedToGallery = useHistoryStore((state) => state.markSavedToGallery);

  const [busyId, setBusyId] = useState<string | null>(null);
  const [clearing, setClearing] = useState(false);

  const handlePlay = useCallback(
    (entry: HistoryEntry) => {
      if (!fileExists(entry.fileUri)) {
        Alert.alert(
          'File not found',
          'This file is no longer on your device. You can remove the entry or download it again.',
          [
            { text: 'Cancel', style: 'cancel' },
            {
              text: 'Remove entry',
              style: 'destructive',
              onPress: () => {
                removeGalleryAsset(entry.assetId);
                removeEntry(entry.id);
              },
            },
          ],
        );
        return;
      }
      router.push({ pathname: '/player', params: { id: entry.id } });
    },
    [removeEntry, router],
  );

  const handleShare = useCallback(async (entry: HistoryEntry) => {
    try {
      await shareLocalFile(entry.fileUri, entry.kind, entry.title);
    } catch (error) {
      Alert.alert('Could not share', error instanceof Error ? error.message : 'Please try again.');
    }
  }, []);

  const performDelete = useCallback(
    async (entry: HistoryEntry) => {
      setBusyId(entry.id);
      try {
        await removeGalleryAsset(entry.assetId);
        deleteLocalFile(entry.fileUri);
        removeEntry(entry.id);
      } finally {
        setBusyId(null);
      }
    },
    [removeEntry],
  );

  const confirmDelete = useCallback(
    (entry: HistoryEntry) => {
      Alert.alert(
        'Delete download?',
        `"${entry.title}" will be removed from VidGrab${entry.savedToGallery ? ' and from your gallery' : ''}. This cannot be undone.`,
        [
          { text: 'Cancel', style: 'cancel' },
          { text: 'Delete', style: 'destructive', onPress: () => void performDelete(entry) },
        ],
      );
    },
    [performDelete],
  );

  const handleSaveToGallery = useCallback(
    async (entry: HistoryEntry) => {
      setBusyId(entry.id);
      try {
        const result = await saveToGallery(entry.fileUri, entry.kind);
        if (result.savedToGallery) {
          markSavedToGallery(entry.id, result.assetId);
          Alert.alert('Saved', 'Added to your gallery.');
          return;
        }
        if (result.permissionDenied) {
          Alert.alert(
            'Gallery access needed',
            'Allow VidGrab to access photos and media in Settings, then tap Save again.',
            [
              { text: 'Not now', style: 'cancel' },
              { text: 'Open Settings', onPress: () => void openAppSettings() },
            ],
          );
          return;
        }
        Alert.alert('Could not save', 'The file could not be added to your gallery. Please try again.');
      } finally {
        setBusyId(null);
      }
    },
    [markSavedToGallery],
  );

  const performClearAll = useCallback(async () => {
    setClearing(true);
    try {
      for (const entry of entries) {
        await removeGalleryAsset(entry.assetId);
        deleteLocalFile(entry.fileUri);
      }
      clear();
    } finally {
      setClearing(false);
    }
  }, [clear, entries]);

  const confirmClearAll = useCallback(() => {
    if (entries.length === 0 || clearing) return;
    Alert.alert(
      'Clear all history?',
      'This deletes every downloaded file from VidGrab and removes saved copies from your gallery.',
      [
        { text: 'Cancel', style: 'cancel' },
        { text: 'Clear all', style: 'destructive', onPress: () => void performClearAll() },
      ],
    );
  }, [clearing, entries.length, performClearAll]);

  return (
    <GlassBackground>
      <SafeAreaView className="flex-1" edges={['top']}>
        <View className="flex-1 px-5 pt-4">
          <ScreenHeader
            title="History"
            subtitle={
              entries.length > 0
                ? `${entries.length} saved download${entries.length === 1 ? '' : 's'}`
                : 'Play, share or delete your downloads.'
            }
            right={
              entries.length > 0 ? (
                <Pressable
                  accessibilityRole="button"
                  accessibilityLabel="Clear all history"
                  disabled={clearing}
                  onPress={confirmClearAll}
                  className={`rounded-pill border border-red-400/30 bg-red-500/10 px-3.5 py-1.5 active:bg-red-500/20 ${
                    clearing ? 'opacity-40' : ''
                  }`}
                >
                  <Text className="text-xs font-sans-semi text-red-500 dark:text-red-400">Clear all</Text>
                </Pressable>
              ) : undefined
            }
          />

          {!hydrated ? (
            <View className="flex-1 items-center justify-center">
              <ActivityIndicator size="large" color={colors.brand} />
            </View>
          ) : (
            <FlatList
              className="flex-1"
              data={entries}
              keyExtractor={(item) => item.id}
              renderItem={({ item }) => (
                <HistoryItem
                  entry={item}
                  disabled={busyId === item.id || clearing}
                  onPlay={() => handlePlay(item)}
                  onShare={() => void handleShare(item)}
                  onDelete={() => confirmDelete(item)}
                  onSaveToGallery={() => void handleSaveToGallery(item)}
                />
              )}
              contentContainerClassName="pb-32 pt-5"
              showsVerticalScrollIndicator={false}
              ListEmptyComponent={
                <EmptyState
                  className="mt-10"
                  icon="time-outline"
                  title="No downloads yet"
                  message="Paste a link on the Home tab and your saved videos and songs will show up here."
                  actionLabel="Go to Home"
                  onAction={() => router.navigate('/')}
                />
              }
            />
          )}
        </View>
      </SafeAreaView>
    </GlassBackground>
  );
}
