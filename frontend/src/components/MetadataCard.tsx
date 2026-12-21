import { LinearGradient } from 'expo-linear-gradient';
import { Image, StyleSheet, Text, View } from 'react-native';

import { useThemeColors } from '@/hooks/useThemeColors';
import { formatCompactNumber, formatDuration } from '@/lib/format';
import type { MediaInfo } from '@/types/media';

import { Card } from './Card';
import { Icon } from './Icon';
import { PlatformBadge } from './PlatformBadge';

export function MetadataCard({ info }: { info: MediaInfo }) {
  const { colors } = useThemeColors();
  const meta = [
    info.uploader,
    info.view_count && info.view_count > 0 ? `${formatCompactNumber(info.view_count)} views` : null,
  ].filter(Boolean);

  return (
    <Card className="overflow-hidden">
      <View className="aspect-video w-full items-center justify-center bg-slate-900/10 dark:bg-slate-950/60">
        {info.thumbnail ? (
          <Image
            source={{ uri: info.thumbnail }}
            className="h-full w-full"
            resizeMode="cover"
            accessibilityLabel={`Thumbnail for ${info.title}`}
          />
        ) : (
          <Icon name="film-outline" size={44} color={colors.muted} />
        )}
        <LinearGradient
          pointerEvents="none"
          colors={['rgba(0,0,0,0.0)', 'rgba(0,0,0,0.38)']}
          start={{ x: 0.5, y: 0.55 }}
          end={{ x: 0.5, y: 1 }}
          style={StyleSheet.absoluteFill}
        />
        <View className="absolute left-3 top-3 rounded-pill bg-white/85 p-0.5 dark:bg-slate-950/70">
          <PlatformBadge platform={info.platform} />
        </View>
        {info.duration > 0 ? (
          <View className="absolute bottom-3 right-3 flex-row items-center gap-1 rounded-pill border border-white/25 bg-black/55 px-2.5 py-1">
            <Icon name="time-outline" size={12} color="#FFFFFF" />
            <Text className="text-2xs font-sans-semi text-white">{formatDuration(info.duration)}</Text>
          </View>
        ) : null}
      </View>
      <View className="p-4">
        <Text
          numberOfLines={2}
          className="text-base font-sans-bold leading-6 text-slate-900 dark:text-white"
        >
          {info.title}
        </Text>
        {meta.length > 0 ? (
          <Text
            numberOfLines={1}
            className="mt-1.5 text-xs font-sans-medium text-slate-500 dark:text-slate-400"
          >
            {meta.join(' · ')}
          </Text>
        ) : null}
      </View>
    </Card>
  );
}
