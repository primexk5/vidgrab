import type { ReactNode } from 'react';
import { Text, TextInput, View, type TextInputProps } from 'react-native';

import { useThemeColors } from '@/hooks/useThemeColors';

interface InputProps extends Omit<TextInputProps, 'style' | 'className'> {
  label?: string;
  error?: string | null;
  hint?: string;
  right?: ReactNode;
  containerClassName?: string;
}

export function Input({
  label,
  error,
  hint,
  right,
  containerClassName = '',
  editable = true,
  ...rest
}: InputProps) {
  const { colors } = useThemeColors();

  return (
    <View className={containerClassName}>
      {label ? (
        <Text className="mb-2 text-[13px] font-sans-semi text-slate-700 dark:text-slate-200">{label}</Text>
      ) : null}
      <View
        className={`flex-row items-center rounded-input border bg-white/60 px-4 dark:bg-slate-950/45 ${
          error ? 'border-red-400 dark:border-red-500/70' : 'border-white/80 dark:border-white/15'
        } ${editable ? '' : 'opacity-60'}`}
      >
        <TextInput
          editable={editable}
          placeholderTextColor={colors.muted}
          selectionColor={colors.brand}
          className="min-h-12 flex-1 py-3 font-sans text-[15px] text-slate-900 dark:text-slate-50"
          {...rest}
        />
        {right}
      </View>
      {error ? (
        <Text className="mt-2 text-xs font-sans-medium text-red-500 dark:text-red-400">{error}</Text>
      ) : hint ? (
        <Text className="mt-2 text-xs font-sans text-slate-500 dark:text-slate-400">{hint}</Text>
      ) : null}
    </View>
  );
}
