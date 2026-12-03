'use client';

import { create } from 'zustand';

interface FilterState {
  activeTagIds: string[];
  toggleTag: (id: string) => void;
  clear: () => void;
}

export const useFilterStore = create<FilterState>((set) => ({
  activeTagIds: [],
  toggleTag: (id) =>
    set((s) => ({
      activeTagIds: s.activeTagIds.includes(id)
        ? s.activeTagIds.filter((x) => x !== id)
        : [...s.activeTagIds, id],
    })),
  clear: () => set({ activeTagIds: [] }),
}));
