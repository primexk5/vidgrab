import { Image, Pressable, Text, View } from 'react-native';

import { useThemeColors } from '@/hooks/useThemeColors';
import { formatBytes, formatDuration, formatSavedDate } from '@/lib/format';
import type { HistoryEntry } from '@/types/download';

import { Card } from './Card';
import { Icon, type IconName } from './Icon';
import { PlatformBadge } from './PlatformBadge';

interface HistoryItemProps {
  entry: HistoryEntry;
  disabled?: boolean;
  onPlay: () => void;
  onShare: () => void;
  onDelete: () => void;
  onSaveToGallery: () => void;
}

interface ActionButtonProps {
  icon: IconName;
  label: string;
  color: string;
  onPress: () => void;
  disabled?: boolean;
  tone?: 'default' | 'danger';
}

function ActionButton({ icon, label, color, onPress, disabled, tone = 'default' }: ActionButtonProps) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      disabled={disabled}
      onPress={onPress}
      className={`flex-1 flex-row items-center justify-center gap-1.5 rounded-chip border py-2 ${
        tone === 'danger'
          ? 'border-red-400/25 bg-red-500/10 active:bg-red-500/20'
          : 'border-white/65 bg-white/45 active:bg-white/75 dark:border-white/10 dark:bg-white/5 dark:active:bg-white/15'
      } ${disabled ? 'opacity-40' : ''}`}
    >
      <Icon name={icon} size={14} color={color} />
      <Text
        className={`text-2xs font-sans-semi ${
          tone === 'danger' ? 'text-red-500 dark:text-red-400' : 'text-slate-700 dark:text-slate-200'
        }`}
      >
        {label}
      </Text>
    </Pressable>
  );
}

export function HistoryItem({ entry, disabled = false, onPlay, onShare, onDelete, onSaveToGallery }: HistoryItemProps) {
  const { colors } = useThemeColors();
  const isVideo = entry.kind === 'video';

  return (
    <Card className={`mb-3.5 p-3.5 ${disabled ? 'opacity-60' : ''}`}>
      <View className="flex-row">
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`Play ${entry.title}`}
          disabled={disabled}
          onPress={onPlay}
          className="h-[78px] w-28 items-center justify-center overflow-hidden rounded-xl border border-white/40 bg-slate-900/10 active:opacity-80 dark:border-white/10 dark:bg-slate-950/60"
        >
          {entry.thumbnail ? (
            <Image source={{ uri: entry.thumbnail }} className="h-full w-full" resizeMode="cover" />
          ) : (
            <Icon name={isVideo ? 'videocam-outline' : 'musical-notes-outline'} size={26} color={colors.muted} />
          )}
          <View className="absolute inset-0 items-center justify-center bg-black/20">
            <View className="h-8 w-8 items-center justify-center rounded-full border border-white/40 bg-black/45">
              <Icon name="play" size={15} color="#FFFFFF" />
            </View>
          </View>
          {isVideo && entry.duration > 0 ? (
            <View className="absolute bottom-1 right-1 rounded-md border border-white/20 bg-black/60 px-1.5 py-0.5">
              <Text className="text-[10px] font-sans-semi text-white">{formatDuration(entry.duration)}</Text>
            </View>
          ) : null}
        </Pressable>

        <View className="ml-3.5 flex-1">
          <Text numberOfLines={2} className="text-sm font-sans-semi leading-5 text-slate-900 dark:text-slate-50">
            {entry.title}
          </Text>
          <View className="mt-1.5 flex-row flex-wrap items-center gap-x-2 gap-y-1">
            <PlatformBadge platform={entry.platform} size="sm" />
            <Text className="text-2xs font-sans-medium text-slate-500 dark:text-slate-400">
              {isVideo ? 'MP4' : 'MP3'} · {entry.quality}
              {entry.filesize > 0 ? ` · ${formatBytes(entry.filesize)}` : ''}
            </Text>
          </View>
          <Text numberOfLines={1} className="mt-1 text-2xs font-sans text-slate-500 dark:text-slate-400">
            {formatSavedDate(entry.savedAt)} · {entry.savedToGallery ? 'In gallery' : 'In app storage'}
          </Text>
        </View>
      </View>

      <View className="mt-3 flex-row items-center gap-2 border-t border-slate-900/10 pt-3 dark:border-white/10">
        <ActionButton icon="play-outline" label="Play" color={colors.text} onPress={onPlay} disabled={disabled} />
        <ActionButton
          icon="share-social-outline"
          label="Share"
          color={colors.text}
          onPress={onShare}
          disabled={disabled}
        />
        {!entry.savedToGallery ? (
          <ActionButton
            icon="download-outline"
            label="Save"
            color={colors.brand}
            onPress={onSaveToGallery}
            disabled={disabled}
          />
        ) : null}
        <ActionButton
          icon="trash-outline"
          label="Delete"
          color={colors.danger}
          onPress={onDelete}
          disabled={disabled}
          tone="danger"
        />
      </View>
    </Card>
  );
}
