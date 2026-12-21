import Ionicons from '@expo/vector-icons/Ionicons';
import { BlurView } from 'expo-blur';
import { GlassView, isLiquidGlassAvailable } from 'expo-glass-effect';
import { Tabs } from 'expo-router';
import { Platform, StyleSheet, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useThemeColors } from '@/hooks/useThemeColors';
import { isDownloadBusy, useDownloadStore } from '@/store/downloadStore';

const useNativeLiquidGlass = Platform.OS === 'ios' && isLiquidGlassAvailable();

function GlassTabBarBackground() {
  const { isDark } = useThemeColors();

  return (
    <View style={StyleSheet.absoluteFill} className="overflow-hidden rounded-[28px]">
      {useNativeLiquidGlass ? (
        <GlassView
          glassEffectStyle="regular"
          colorScheme={isDark ? 'dark' : 'light'}
          style={StyleSheet.absoluteFill}
        />
      ) : (
        <BlurView
          intensity={isDark ? 45 : 65}
          tint={isDark ? 'dark' : 'light'}
          blurMethod="dimezisBlurViewSdk31Plus"
          style={StyleSheet.absoluteFill}
        />
      )}
      <View
        pointerEvents="none"
        className="bg-white/70 dark:bg-slate-900/65"
        style={StyleSheet.absoluteFill}
      />
    </View>
  );
}

/**
 * Floating glassmorphic bottom tabs built on Expo Router's React Navigation
 * tab navigator (Home, Download, History).
 */
export default function TabLayout() {
  const { colors, isDark } = useThemeColors();
  const insets = useSafeAreaInsets();
  const downloadBusy = useDownloadStore((state) => isDownloadBusy(state.active));

  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: colors.brand,
        tabBarInactiveTintColor: colors.muted,
        tabBarBackground: () => <GlassTabBarBackground />,
        // React Navigation options cannot be styled with className.
        tabBarStyle: {
          position: 'absolute',
          left: 16,
          right: 16,
          bottom: Math.max(insets.bottom, 12),
          height: 64,
          paddingBottom: 8,
          paddingTop: 8,
          borderRadius: 28,
          backgroundColor: 'transparent',
          borderTopWidth: 1,
          borderWidth: 1,
          borderColor: colors.glassBorder,
          borderTopColor: colors.glassBorder,
          shadowColor: isDark ? '#000000' : '#444CE7',
          shadowOffset: { width: 0, height: 10 },
          shadowOpacity: isDark ? 0.45 : 0.12,
          shadowRadius: 24,
          elevation: 10,
        },
        tabBarLabelStyle: {
          fontFamily: 'PlusJakartaSans_600SemiBold',
          fontSize: 11,
        },
        sceneStyle: { backgroundColor: 'transparent' },
      }}
    >
      <Tabs.Screen
        name="index"
        options={{
          title: 'Home',
          tabBarIcon: ({ color, focused }) => (
            <Ionicons name={focused ? 'home' : 'home-outline'} size={22} color={(color ?? colors.muted) as string} />
          ),
        }}
      />
      <Tabs.Screen
        name="download"
        options={{
          title: 'Download',
          tabBarBadge: downloadBusy ? '' : undefined,
          tabBarBadgeStyle: {
            backgroundColor: colors.brand,
            minWidth: 9,
            height: 9,
            borderRadius: 5,
            top: 4,
            right: -4,
          },
          tabBarIcon: ({ color, focused }) => (
            <Ionicons
              name={focused ? 'arrow-down-circle' : 'arrow-down-circle-outline'}
              size={23}
              color={(color ?? colors.muted) as string}
            />
          ),
        }}
      />
      <Tabs.Screen
        name="history"
        options={{
          title: 'History',
          tabBarIcon: ({ color, focused }) => (
            <Ionicons name={focused ? 'time' : 'time-outline'} size={22} color={(color ?? colors.muted) as string} />
          ),
        }}
      />
    </Tabs>
  );
}
