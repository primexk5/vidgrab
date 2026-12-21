import { Pressable, View } from 'react-native';

import type { ThemePreference } from '@/config';
import { useThemeColors } from '@/hooks/useThemeColors';
import { useThemeStore } from '@/store/themeStore';

import { Icon, type IconName } from './Icon';

const OPTIONS: { value: ThemePreference; icon: IconName; label: string }[] = [
  { value: 'system', icon: 'phone-portrait-outline', label: 'Use system theme' },
  { value: 'light', icon: 'sunny-outline', label: 'Light theme' },
  { value: 'dark', icon: 'moon-outline', label: 'Dark theme' },
];

/** Three-state glassmorphic appearance switch: System / Light / Dark, stored in Zustand. */
export function ThemeToggle() {
  const preference = useThemeStore((state) => state.preference);
  const setPreference = useThemeStore((state) => state.setPreference);
  const { colors, isDark } = useThemeColors();

  return (
    <View
      accessibilityRole="radiogroup"
      accessibilityLabel="App appearance"
      className="flex-row items-center rounded-pill border border-white/80 bg-white/55 p-1 dark:border-white/15 dark:bg-slate-900/55"
    >
      {OPTIONS.map((option) => {
        const selected = preference === option.value;
        return (
          <Pressable
            key={option.value}
            accessibilityRole="radio"
            accessibilityLabel={option.label}
            accessibilityState={{ selected }}
            onPress={() => setPreference(option.value)}
            className={`h-8 w-8 items-center justify-center rounded-full ${
              selected
                ? 'bg-brand-600 dark:bg-brand-500'
                : 'active:bg-slate-900/5 dark:active:bg-white/10'
            }`}
          >
            <Icon name={option.icon} size={16} color={selected ? '#FFFFFF' : isDark ? colors.muted : '#64748B'} />
          </Pressable>
        );
      })}
    </View>
  );
}
