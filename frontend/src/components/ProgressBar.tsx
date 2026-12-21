import { View } from 'react-native';

type ProgressTone = 'brand' | 'success' | 'danger' | 'muted';
type ProgressHeight = 'sm' | 'md' | 'lg';

interface ProgressBarProps {
  /** Progress from 0 to 100. */
  progress: number;
  tone?: ProgressTone;
  height?: ProgressHeight;
  className?: string;
}

const HEIGHT_CLASS: Record<ProgressHeight, string> = {
  sm: 'h-1.5',
  md: 'h-2.5',
  lg: 'h-3.5',
};

const TONE_CLASS: Record<ProgressTone, string> = {
  brand: 'bg-brand-600 dark:bg-brand-400',
  success: 'bg-emerald-500',
  danger: 'bg-red-500',
  muted: 'bg-slate-400 dark:bg-slate-500',
};

export function ProgressBar({ progress, tone = 'brand', height = 'md', className = '' }: ProgressBarProps) {
  const clamped = Math.max(0, Math.min(100, Number.isFinite(progress) ? progress : 0));

  return (
    <View
      accessibilityRole="progressbar"
      accessibilityValue={{ min: 0, max: 100, now: Math.round(clamped) }}
      className={`w-full overflow-hidden rounded-full border border-white/40 bg-slate-900/10 dark:border-white/10 dark:bg-white/10 ${HEIGHT_CLASS[height]} ${className}`}
    >
      {/* NativeWind cannot express a runtime percentage width, so this one style prop is inline. */}
      <View className={`h-full rounded-full ${TONE_CLASS[tone]}`} style={{ width: `${clamped}%` }} />
    </View>
  );
}
