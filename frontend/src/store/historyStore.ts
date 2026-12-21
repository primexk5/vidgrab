import AsyncStorage from '@react-native-async-storage/async-storage';
import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';

import { HISTORY_STORAGE_KEY, MAX_HISTORY_ENTRIES } from '@/config';
import type { HistoryEntry } from '@/types/download';

interface HistoryState {
  entries: HistoryEntry[];
  hydrated: boolean;
  addEntry: (entry: HistoryEntry) => void;
  removeEntry: (id: string) => void;
  clear: () => void;
  markSavedToGallery: (id: string, assetId: string | null) => void;
  markHydrated: () => void;
}

export const useHistoryStore = create<HistoryState>()(
  persist(
    (set) => ({
      entries: [],
      hydrated: false,
      addEntry: (entry) =>
        set((state) => ({
          entries: [entry, ...state.entries.filter((item) => item.id !== entry.id)].slice(0, MAX_HISTORY_ENTRIES),
        })),
      removeEntry: (id) => set((state) => ({ entries: state.entries.filter((item) => item.id !== id) })),
      clear: () => set({ entries: [] }),
      markSavedToGallery: (id, assetId) =>
        set((state) => ({
          entries: state.entries.map((item) =>
            item.id === id
              ? { ...item, savedToGallery: assetId !== null, assetId: assetId ?? item.assetId }
              : item,
          ),
        })),
      markHydrated: () => set({ hydrated: true }),
    }),
    {
      name: HISTORY_STORAGE_KEY,
      storage: createJSONStorage(() => AsyncStorage),
      version: 1,
      partialize: (state) => ({ entries: state.entries }),
      onRehydrateStorage: () => (state) => {
        if (state) {
          state.markHydrated();
        } else {
          useHistoryStore.setState({ hydrated: true });
        }
      },
    },
  ),
);
