import { LinearGradient } from 'expo-linear-gradient';
import { ActivityIndicator, Pressable, StyleSheet, Text, type PressableProps } from 'react-native';

import { useThemeColors } from '@/hooks/useThemeColors';

import { Icon, type IconName } from './Icon';

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'outline';
type ButtonSize = 'sm' | 'md' | 'lg';

interface ButtonProps extends Omit<PressableProps, 'children' | 'style'> {
  label: string;
  variant?: ButtonVariant;
  size?: ButtonSize;
  icon?: IconName;
  iconRight?: IconName;
  loading?: boolean;
  className?: string;
  textClassName?: string;
}

const CONTAINER_BY_VARIANT: Record<ButtonVariant, string> = {
  primary: 'overflow-hidden border border-white/25',
  secondary:
    'border border-brand-500/25 bg-brand-500/12 active:bg-brand-500/20 dark:border-brand-400/25 dark:bg-brand-400/15 dark:active:bg-brand-400/25',
  ghost: 'bg-transparent active:bg-slate-900/5 dark:active:bg-white/10',
  danger: 'border border-red-400/40 bg-red-500/90 active:bg-red-600',
  outline:
    'border border-white/80 bg-white/50 active:bg-white/75 dark:border-white/15 dark:bg-white/5 dark:active:bg-white/15',
};

const TEXT_BY_VARIANT: Record<ButtonVariant, string> = {
  primary: 'text-white',
  secondary: 'text-brand-700 dark:text-brand-200',
  ghost: 'text-slate-700 dark:text-slate-200',
  danger: 'text-white',
  outline: 'text-slate-700 dark:text-slate-200',
};

const SIZE_BY_BUTTON: Record<ButtonSize, string> = {
  sm: 'min-h-9 rounded-chip px-3.5 py-2',
  md: 'min-h-12 rounded-input px-4 py-3',
  lg: 'min-h-13 rounded-input px-5 py-3.5',
};

const TEXT_SIZE_BY_BUTTON: Record<ButtonSize, string> = {
  sm: 'text-[13px]',
  md: 'text-sm',
  lg: 'text-[15px]',
};

export function Button({
  label,
  variant = 'primary',
  size = 'lg',
  icon,
  iconRight,
  loading = false,
  disabled,
  className = '',
  textClassName = '',
  ...rest
}: ButtonProps) {
  const { isDark } = useThemeColors();
  const isDisabled = Boolean(disabled) || loading;

  const iconColor = (() => {
    if (variant === 'primary' || variant === 'danger') return '#FFFFFF';
    if (variant === 'secondary') return isDark ? '#C7D7FE' : '#3538CD';
    return isDark ? '#E2E8F0' : '#334155';
  })();

  const spinnerColor = variant === 'primary' || variant === 'danger' ? '#FFFFFF' : isDark ? '#C7D7FE' : '#444CE7';
  const iconSize = size === 'sm' ? 15 : 18;

  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled: isDisabled, busy: loading }}
      disabled={isDisabled}
      className={`flex-row items-center justify-center gap-2 rounded-input ${SIZE_BY_BUTTON[size]} ${CONTAINER_BY_VARIANT[variant]} ${
        isDisabled ? 'opacity-50' : 'active:opacity-90'
      } ${className}`}
      style={
        variant === 'primary'
          ? {
              shadowColor: '#444CE7',
              shadowOffset: { width: 0, height: 6 },
              shadowOpacity: isDark ? 0.45 : 0.25,
              shadowRadius: 14,
              elevation: 5,
            }
          : undefined
      }
      {...rest}
    >
      {variant === 'primary' ? (
        <LinearGradient
          pointerEvents="none"
          colors={isDark ? ['#6172F3', '#444CE7'] : ['#4F46E5', '#444CE7']}
          start={{ x: 0, y: 0 }}
          end={{ x: 1, y: 1 }}
          style={StyleSheet.absoluteFill}
        />
      ) : null}
      {loading ? (
        <ActivityIndicator size="small" color={spinnerColor} />
      ) : icon ? (
        <Icon name={icon} size={iconSize} color={iconColor} />
      ) : null}
      <Text
        numberOfLines={1}
        className={`font-sans-semi ${TEXT_SIZE_BY_BUTTON[size]} ${TEXT_BY_VARIANT[variant]} ${textClassName}`}
      >
        {label}
      </Text>
      {iconRight && !loading ? <Icon name={iconRight} size={iconSize} color={iconColor} /> : null}
    </Pressable>
  );
}
