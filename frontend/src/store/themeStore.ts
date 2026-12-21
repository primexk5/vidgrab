import AsyncStorage from '@react-native-async-storage/async-storage';
import { colorScheme } from 'nativewind';
import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';

import { THEME_STORAGE_KEY, type ThemePreference } from '@/config';

interface ThemeState {
  preference: ThemePreference;
  hydrated: boolean;
  setPreference: (preference: ThemePreference) => void;
  markHydrated: () => void;
}

export const useThemeStore = create<ThemeState>()(
  persist(
    (set) => ({
      preference: 'system',
      hydrated: false,
      setPreference: (preference) => {
        // Apply to NativeWind's color scheme immediately; 'system' follows the device.
        colorScheme.set(preference);
        set({ preference });
      },
      markHydrated: () => set({ hydrated: true }),
    }),
    {
      name: THEME_STORAGE_KEY,
      storage: createJSONStorage(() => AsyncStorage),
      partialize: (state) => ({ preference: state.preference }),
      onRehydrateStorage: () => (state) => {
        if (state) {
          colorScheme.set(state.preference);
          state.markHydrated();
        } else {
          // Storage failed or was empty; fall back to the system theme.
          useThemeStore.setState({ hydrated: true });
        }
      },
    },
  ),
);
