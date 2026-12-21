import { useColorScheme } from 'nativewind';

import { palette, type Palette } from '@/theme/colors';

/** Reactive light/dark palette for props that cannot be styled with className. */
export function useThemeColors(): { isDark: boolean; colors: Palette } {
  const { colorScheme } = useColorScheme();
  const isDark = colorScheme === 'dark';
  return { isDark, colors: isDark ? palette.dark : palette.light };
}
