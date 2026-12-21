import MaterialCommunityIcons from '@expo/vector-icons/MaterialCommunityIcons';
import { Text, View } from 'react-native';

import { useThemeColors } from '@/hooks/useThemeColors';
import { PLATFORM_LABELS } from '@/lib/platform';
import type { Platform } from '@/types/media';

import { Icon, type IconName } from './Icon';

interface PlatformBadgeProps {
  platform: Platform;
  size?: 'sm' | 'md';
  className?: string;
}

const CONTAINER: Record<Platform, string> = {
  youtube: 'border-red-500/20 bg-red-500/10 dark:border-red-400/25 dark:bg-red-500/15',
  facebook: 'border-blue-500/20 bg-blue-500/10 dark:border-blue-400/25 dark:bg-blue-500/15',
  tiktok: 'border-slate-500/20 bg-slate-900/5 dark:border-white/15 dark:bg-white/10',
  spotify: 'border-emerald-500/20 bg-emerald-500/10 dark:border-emerald-400/25 dark:bg-emerald-500/15',
};

const LABEL: Record<Platform, string> = {
  youtube: 'text-red-600 dark:text-red-300',
  facebook: 'text-blue-600 dark:text-blue-300',
  tiktok: 'text-slate-800 dark:text-slate-100',
  spotify: 'text-emerald-700 dark:text-emerald-300',
};

const ICON_NAME: Record<Exclude<Platform, 'spotify'>, IconName> = {
  youtube: 'logo-youtube',
  facebook: 'logo-facebook',
  tiktok: 'logo-tiktok',
};

export function PlatformBadge({ platform, size = 'md', className = '' }: PlatformBadgeProps) {
  const { isDark } = useThemeColors();
  const iconColor =
    platform === 'youtube'
      ? '#FF0033'
      : platform === 'facebook'
        ? '#1877F2'
        : platform === 'spotify'
          ? '#1DB954'
          : isDark
            ? '#F8FAFC'
            : '#0F172A';
  const iconSize = size === 'sm' ? 10 : 12;

  return (
    <View
      className={`flex-row items-center self-start rounded-pill border ${
        size === 'sm' ? 'gap-1 px-2 py-0.5' : 'gap-1.5 px-2.5 py-1'
      } ${CONTAINER[platform]} ${className}`}
    >
      {platform === 'spotify' ? (
        <MaterialCommunityIcons name="spotify" size={iconSize + 1} color={iconColor} />
      ) : (
        <Icon name={ICON_NAME[platform]} size={iconSize} color={iconColor} />
      )}
      <Text className={`font-sans-semi ${size === 'sm' ? 'text-[10px]' : 'text-2xs'} ${LABEL[platform]}`}>
        {PLATFORM_LABELS[platform]}
      </Text>
    </View>
  );
}
