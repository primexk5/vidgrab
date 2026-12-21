import type { ReactNode } from 'react';
import { Text, View } from 'react-native';

interface ScreenHeaderProps {
  title: string;
  subtitle?: string;
  right?: ReactNode;
  className?: string;
}

export function ScreenHeader({ title, subtitle, right, className = '' }: ScreenHeaderProps) {
  return (
    <View className={`flex-row items-center justify-between ${className}`}>
      <View className="flex-1 pr-3">
        <Text className="text-2xl font-sans-xbold text-slate-900 dark:text-white">{title}</Text>
        {subtitle ? (
          <Text className="mt-1 text-sm font-sans text-slate-500 dark:text-slate-400">{subtitle}</Text>
        ) : null}
      </View>
      {right}
    </View>
  );
}
