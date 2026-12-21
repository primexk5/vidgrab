import { BlurView } from 'expo-blur';
import { GlassView, isLiquidGlassAvailable } from 'expo-glass-effect';
import { LinearGradient } from 'expo-linear-gradient';
import type { ReactNode } from 'react';
import { Platform, StyleSheet, View, type ViewProps } from 'react-native';

import { useThemeColors } from '@/hooks/useThemeColors';

type CardVariant = 'default' | 'elevated' | 'subtle';

interface CardProps extends ViewProps {
  children: ReactNode;
  variant?: CardVariant;
  intensity?: number;
  className?: string;
}

const TINT_CLASS_BY_VARIANT: Record<CardVariant, string> = {
  default: 'bg-white/60 dark:bg-slate-900/50',
  elevated: 'bg-white/75 dark:bg-slate-900/65',
  subtle: 'bg-white/45 dark:bg-slate-900/35',
};

const BORDER_CLASS_BY_VARIANT: Record<CardVariant, string> = {
  default: 'border-white/75 dark:border-white/15',
  elevated: 'border-white/90 dark:border-white/20',
  subtle: 'border-white/55 dark:border-white/10',
};

const useNativeLiquidGlass = Platform.OS === 'ios' && isLiquidGlassAvailable();

export function Card({
  children,
  variant = 'default',
  intensity,
  className = '',
  style,
  ...rest
}: CardProps) {
  const { isDark } = useThemeColors();
  const blurIntensity = intensity ?? (isDark ? 36 : 52);

  return (
    <View
      className={`overflow-hidden rounded-card border ${BORDER_CLASS_BY_VARIANT[variant]} ${className}`}
      style={[
        {
          shadowColor: isDark ? '#000000' : '#444CE7',
          shadowOffset: { width: 0, height: 10 },
          shadowOpacity: isDark ? 0.35 : 0.08,
          shadowRadius: 24,
          elevation: 6,
        },
        style,
      ]}
      {...rest}
    >
      {useNativeLiquidGlass ? (
        <GlassView
          glassEffectStyle="regular"
          colorScheme={isDark ? 'dark' : 'light'}
          style={StyleSheet.absoluteFill}
        />
      ) : (
        <BlurView
          intensity={blurIntensity}
          tint={isDark ? 'dark' : 'light'}
          blurMethod="dimezisBlurViewSdk31Plus"
          style={StyleSheet.absoluteFill}
        />
      )}
      <View pointerEvents="none" className={TINT_CLASS_BY_VARIANT[variant]} style={StyleSheet.absoluteFill} />
      <LinearGradient
        pointerEvents="none"
        colors={
          isDark
            ? ['rgba(255,255,255,0.09)', 'rgba(255,255,255,0.0)']
            : ['rgba(255,255,255,0.55)', 'rgba(255,255,255,0.0)']
        }
        start={{ x: 0.5, y: 0 }}
        end={{ x: 0.5, y: 0.45 }}
        style={StyleSheet.absoluteFill}
      />
      {children}
    </View>
  );
}
