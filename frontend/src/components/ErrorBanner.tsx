import { Pressable, Text, View } from 'react-native';

import { Icon } from './Icon';

interface ErrorBannerProps {
  title?: string;
  message: string;
  actionLabel?: string;
  onAction?: () => void;
  className?: string;
}

export function ErrorBanner({ title, message, actionLabel, onAction, className = '' }: ErrorBannerProps) {
  return (
    <View
      accessibilityRole="alert"
      className={`flex-row items-start gap-3 rounded-input border border-red-400/35 bg-red-500/10 p-4 dark:border-red-400/25 dark:bg-red-500/15 ${className}`}
    >
      <View className="mt-0.5">
        <Icon name="alert-circle" size={20} color="#F04438" />
      </View>
      <View className="flex-1">
        {title ? <Text className="text-sm font-sans-semi text-red-700 dark:text-red-300">{title}</Text> : null}
        <Text className={`text-[13px] font-sans leading-5 text-red-600 dark:text-red-200 ${title ? 'mt-0.5' : ''}`}>
          {message}
        </Text>
        {actionLabel && onAction ? (
          <Pressable
            accessibilityRole="button"
            onPress={onAction}
            className="mt-2 self-start rounded-chip border border-red-300/50 bg-white/70 px-3 py-1.5 active:bg-red-100 dark:border-red-400/30 dark:bg-red-500/20 dark:active:bg-red-500/30"
          >
            <Text className="text-xs font-sans-semi text-red-700 dark:text-red-200">{actionLabel}</Text>
          </Pressable>
        ) : null}
      </View>
    </View>
  );
}
