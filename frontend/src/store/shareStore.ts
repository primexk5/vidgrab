import { create } from 'zustand';

interface ShareState {
  /** URL received from an Android share intent that Home has not processed yet. */
  pendingUrl: string | null;
  /** Increments on every share so Home can react even to the same URL twice. */
  nonce: number;
  setPendingUrl: (url: string) => void;
  consumePendingUrl: () => void;
}

export const useShareStore = create<ShareState>()((set) => ({
  pendingUrl: null,
  nonce: 0,
  setPendingUrl: (url) => set((state) => ({ pendingUrl: url, nonce: state.nonce + 1 })),
  consumePendingUrl: () => set({ pendingUrl: null }),
}));
