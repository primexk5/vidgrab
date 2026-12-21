import { Text, View } from 'react-native';

import { useThemeColors } from '@/hooks/useThemeColors';

import { Button } from './Button';
import { Card } from './Card';
import { Icon, type IconName } from './Icon';

interface EmptyStateProps {
  icon: IconName;
  title: string;
  message: string;
  actionLabel?: string;
  onAction?: () => void;
  className?: string;
}

export function EmptyState({ icon, title, message, actionLabel, onAction, className = '' }: EmptyStateProps) {
  const { colors } = useThemeColors();

  return (
    <Card variant="subtle" className={`items-center justify-center px-6 py-12 ${className}`}>
      <View className="h-20 w-20 items-center justify-center rounded-full border border-brand-500/25 bg-brand-500/12 dark:border-brand-400/25 dark:bg-brand-400/15">
        <Icon name={icon} size={36} color={colors.brand} />
      </View>
      <Text className="mt-5 text-center text-lg font-sans-bold text-slate-900 dark:text-white">{title}</Text>
      <Text className="mt-2 max-w-[280px] text-center text-sm font-sans leading-5 text-slate-500 dark:text-slate-400">
        {message}
      </Text>
      {actionLabel && onAction ? (
        <Button label={actionLabel} variant="secondary" size="md" className="mt-6" onPress={onAction} />
      ) : null}
    </Card>
  );
}
