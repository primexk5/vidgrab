import { LinearGradient } from 'expo-linear-gradient';
import type { ReactNode } from 'react';
import { StyleSheet, View } from 'react-native';

import { useThemeColors } from '@/hooks/useThemeColors';

interface GlassBackgroundProps {
  children: ReactNode;
}

/**
 * Full-bleed atmospheric gradient canvas with soft ambient color orbs so
 * frosted glass surfaces have depth and color to refract.
 */
export function GlassBackground({ children }: GlassBackgroundProps) {
  const { colors, isDark } = useThemeColors();

  return (
    <View className="flex-1">
      <LinearGradient
        colors={colors.gradientColors}
        start={{ x: 0, y: 0 }}
        end={{ x: 1, y: 1 }}
        style={StyleSheet.absoluteFill}
      />
      <View pointerEvents="none" style={StyleSheet.absoluteFill}>
        <View
          style={{
            position: 'absolute',
            top: -90,
            left: -70,
            width: 300,
            height: 300,
            borderRadius: 150,
            backgroundColor: isDark ? 'rgba(97, 114, 243, 0.22)' : 'rgba(99, 102, 241, 0.18)',
          }}
        />
        <View
          style={{
            position: 'absolute',
            top: 190,
            right: -110,
            width: 280,
            height: 280,
            borderRadius: 140,
            backgroundColor: isDark ? 'rgba(34, 211, 238, 0.14)' : 'rgba(6, 182, 212, 0.14)',
          }}
        />
        <View
          style={{
            position: 'absolute',
            bottom: 40,
            left: -80,
            width: 260,
            height: 260,
            borderRadius: 130,
            backgroundColor: isDark ? 'rgba(139, 92, 246, 0.16)' : 'rgba(168, 85, 247, 0.11)',
          }}
        />
      </View>
      {children}
    </View>
  );
}
