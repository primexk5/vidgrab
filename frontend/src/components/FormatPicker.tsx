import { useMemo } from 'react';
import { Pressable, Text, View } from 'react-native';

import { useThemeColors } from '@/hooks/useThemeColors';
import { formatBytes } from '@/lib/format';
import type { FormatKind, MediaFormat } from '@/types/media';

import { Icon, type IconName } from './Icon';

interface FormatPickerProps {
  formats: MediaFormat[];
  selectedId: string;
  onSelect: (formatId: string) => void;
}

const VIDEO_ORDER = ['mp4-360', 'mp4-720', 'mp4-1080'];

interface KindOption {
  kind: FormatKind;
  label: string;
  icon: IconName;
}

const KIND_OPTIONS: KindOption[] = [
  { kind: 'video', label: 'MP4 · Video', icon: 'videocam-outline' },
  { kind: 'audio', label: 'MP3 · Audio', icon: 'musical-notes-outline' },
];

export function FormatPicker({ formats, selectedId, onSelect }: FormatPickerProps) {
  const { colors } = useThemeColors();

  const selected = useMemo(
    () => formats.find((format) => format.id === selectedId) ?? formats.find((format) => format.available) ?? formats[0],
    [formats, selectedId],
  );
  const selectedKind: FormatKind = selected?.kind ?? 'video';

  const videoFormats = useMemo(() => {
    const ordered = VIDEO_ORDER.map((id) => formats.find((format) => format.id === id)).filter(
      (format): format is MediaFormat => Boolean(format),
    );
    const extras = formats.filter((format) => format.kind === 'video' && !VIDEO_ORDER.includes(format.id));
    return [...ordered, ...extras];
  }, [formats]);

  const audioFormat = useMemo(() => formats.find((format) => format.kind === 'audio'), [formats]);

  // Spotify tracks (and any audio-only source) have no downloadable video stream.
  const hasVideo = useMemo(() => videoFormats.some((format) => format.available), [videoFormats]);
  const effectiveKind: FormatKind = hasVideo ? selectedKind : 'audio';

  const handleKindPress = (kind: FormatKind) => {
    if (kind === effectiveKind) return;
    if (kind === 'video' && !hasVideo) return;
    if (kind === 'audio') {
      if (audioFormat) onSelect(audioFormat.id);
      return;
    }
    const preferred =
      videoFormats.find((format) => format.id === 'mp4-720' && format.available) ??
      videoFormats.find((format) => format.available) ??
      videoFormats[0];
    if (preferred) onSelect(preferred.id);
  };

  return (
    <View>
      {hasVideo ? (
        <View className="flex-row rounded-input border border-white/60 bg-slate-900/5 p-1 dark:border-white/10 dark:bg-white/5">
          {KIND_OPTIONS.map((option) => {
            const active = option.kind === effectiveKind;
            return (
              <Pressable
                key={option.kind}
                accessibilityRole="tab"
                accessibilityState={{ selected: active }}
                onPress={() => handleKindPress(option.kind)}
                className={`flex-1 flex-row items-center justify-center gap-2 rounded-chip py-2.5 ${
                  active
                    ? 'border border-white/80 bg-white/85 dark:border-white/15 dark:bg-slate-800/90'
                    : 'active:bg-white/40 dark:active:bg-white/10'
                }`}
              >
                <Icon name={option.icon} size={16} color={active ? colors.brand : colors.muted} />
                <Text
                  className={`text-[13px] font-sans-semi ${
                    active ? 'text-slate-900 dark:text-white' : 'text-slate-500 dark:text-slate-400'
                  }`}
                >
                  {option.label}
                </Text>
              </Pressable>
            );
          })}
        </View>
      ) : (
        <View className="flex-row items-center gap-2 rounded-input border border-emerald-500/20 bg-emerald-500/10 px-3.5 py-2.5 dark:border-emerald-400/25 dark:bg-emerald-500/15">
          <Icon name="musical-notes-outline" size={15} color={colors.brand} />
          <Text className="text-[13px] font-sans-semi text-slate-700 dark:text-slate-200">
            Audio only · tracks are downloaded as MP3
          </Text>
        </View>
      )}

      {effectiveKind === 'video' ? (
        <View className="mt-4 flex-row gap-3">
          {videoFormats.map((format) => {
            const isSelected = format.id === selected?.id;
            const disabled = !format.available;
            const subtitle =
              format.actual_height && format.height && format.actual_height !== format.height
                ? `Up to ${format.actual_height}p`
                : format.estimated_size
                  ? `~${formatBytes(format.estimated_size)}`
                  : 'MP4';
            return (
              <Pressable
                key={format.id}
                disabled={disabled}
                accessibilityRole="radio"
                accessibilityState={{ selected: isSelected, disabled }}
                onPress={() => onSelect(format.id)}
                className={`flex-1 items-center rounded-2xl border px-2 py-3.5 ${
                  isSelected
                    ? 'border-brand-500/80 bg-brand-500/15 dark:border-brand-400/70 dark:bg-brand-400/20'
                    : 'border-white/70 bg-white/45 active:bg-white/70 dark:border-white/15 dark:bg-white/5 dark:active:bg-white/10'
                } ${disabled ? 'opacity-40' : ''}`}
              >
                <Text
                  className={`font-sans-bold text-base ${
                    isSelected ? 'text-brand-700 dark:text-brand-200' : 'text-slate-800 dark:text-slate-100'
                  }`}
                >
                  {format.label}
                </Text>
                <Text
                  numberOfLines={1}
                  className={`mt-0.5 text-2xs font-sans-medium ${
                    isSelected ? 'text-brand-600 dark:text-brand-300' : 'text-slate-500 dark:text-slate-400'
                  }`}
                >
                  {subtitle}
                </Text>
              </Pressable>
            );
          })}
        </View>
      ) : audioFormat ? (
        <View
          className={`mt-4 flex-row items-center gap-3 rounded-2xl border p-4 ${
            audioFormat.id === selected?.id
              ? 'border-brand-500/80 bg-brand-500/15 dark:border-brand-400/70 dark:bg-brand-400/20'
              : 'border-white/70 bg-white/45 dark:border-white/15 dark:bg-white/5'
          }`}
        >
          <View className="h-11 w-11 items-center justify-center rounded-full border border-white/80 bg-white/80 dark:border-white/15 dark:bg-slate-900/70">
            <Icon name="musical-notes" size={22} color={colors.brand} />
          </View>
          <View className="flex-1">
            <Text className="text-sm font-sans-bold text-slate-900 dark:text-white">
              MP3 · {audioFormat.quality}
            </Text>
            <Text className="mt-0.5 text-xs font-sans text-slate-500 dark:text-slate-400">
              Audio only
              {audioFormat.estimated_size ? ` · approx. ${formatBytes(audioFormat.estimated_size)}` : ''}
            </Text>
          </View>
          <Icon name="checkmark-circle" size={22} color={colors.brand} />
        </View>
      ) : null}

      {selected?.note ? (
        <View className="mt-3 flex-row items-start gap-1.5">
          <View className="mt-0.5">
            <Icon name="information-circle-outline" size={15} color={colors.muted} />
          </View>
          <Text className="flex-1 text-xs font-sans leading-4 text-slate-500 dark:text-slate-400">
            {selected.note}
          </Text>
        </View>
      ) : null}

      <Text className="mt-3 text-xs font-sans text-slate-500 dark:text-slate-400">
        Selected:{' '}
        <Text className="font-sans-semi text-slate-700 dark:text-slate-200">
          {selected?.kind === 'audio' ? `MP3 · ${selected.quality}` : `MP4 · ${selected?.quality ?? '—'}`}
        </Text>
        {selected?.estimated_size ? ` · approx. ${formatBytes(selected.estimated_size)}` : ''}
      </Text>
    </View>
  );
}
