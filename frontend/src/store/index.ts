import { create } from 'zustand'
import type { NewsCategory } from '@/services/api'

export type Mode = 'home' | 'chat' | 'dashboard' | 'explorer' | 'workbench' | 'analytics' | 'plans' | 'news'
export type AppearanceTheme = 'night' | 'day'
export type AccentPalette = 'jade' | 'cyan' | 'saffron' | 'coral' | 'orchid'

export interface AppearanceSettings {
  theme: AppearanceTheme
  accent: AccentPalette
}

const APPEARANCE_STORAGE_KEY = 'wealthsignal.appearance'
const VALID_THEMES: AppearanceTheme[] = ['night', 'day']
const VALID_ACCENTS: AccentPalette[] = ['jade', 'cyan', 'saffron', 'coral', 'orchid']

function loadAppearance(): AppearanceSettings {
  try {
    const stored = JSON.parse(window.localStorage.getItem(APPEARANCE_STORAGE_KEY) ?? 'null') as Partial<AppearanceSettings> | null
    return {
      theme: VALID_THEMES.includes(stored?.theme as AppearanceTheme) ? stored!.theme! : 'night',
      accent: VALID_ACCENTS.includes(stored?.accent as AccentPalette) ? stored!.accent! : 'jade',
    }
  } catch {
    return { theme: 'night', accent: 'jade' }
  }
}

function applyAppearance(appearance: AppearanceSettings) {
  if (typeof document === 'undefined') return
  document.documentElement.dataset.theme = appearance.theme
  document.documentElement.dataset.accent = appearance.accent
}

const initialAppearance = loadAppearance()
applyAppearance(initialAppearance)

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  timestamp: Date
  data?: unknown   // attached table / chart data
  charts?: unknown[]
}

export interface AppState {
  mode: Mode
  setMode: (m: Mode) => void

  selectedStock: string | null
  setSelectedStock: (s: string | null) => void

  sidebarOpen: boolean
  toggleSidebar: () => void

  rightPanelOpen: boolean
  setRightPanelOpen: (v: boolean) => void

  commandPaletteOpen: boolean
  setCommandPaletteOpen: (v: boolean) => void

  chatHistory: ChatMessage[]
  addMessage: (m: ChatMessage) => void
  clearChat: () => void

  activeDashboard: string
  setActiveDashboard: (d: string) => void
  dashboardPreset: string | null
  setDashboardPreset: (preset: string | null) => void

  selectedSector: string | null
  setSelectedSector: (sector: string | null) => void

  watchlist: string[]
  addToWatchlist: (s: string) => void
  removeFromWatchlist: (s: string) => void

  newsCategory: NewsCategory
  setNewsCategory: (category: NewsCategory) => void

  appearance: AppearanceSettings
  setAppearance: (updates: Partial<AppearanceSettings>) => void
}

export const useStore = create<AppState>((set) => ({
  mode: 'home',
  setMode: (mode) => set({ mode }),

  selectedStock: null,
  setSelectedStock: (selectedStock) => set({ selectedStock, mode: 'explorer' }),

  sidebarOpen: true,
  toggleSidebar: () => set((s) => ({ sidebarOpen: !s.sidebarOpen })),

  rightPanelOpen: false,
  setRightPanelOpen: (rightPanelOpen) => set({ rightPanelOpen }),

  commandPaletteOpen: false,
  setCommandPaletteOpen: (commandPaletteOpen) => set({ commandPaletteOpen }),

  chatHistory: [],
  addMessage: (m) => set((s) => ({ chatHistory: [...s.chatHistory, m] })),
  clearChat: () => set({ chatHistory: [] }),

  activeDashboard: 'overview',
  setActiveDashboard: (activeDashboard) => set({ activeDashboard }),
  dashboardPreset: null,
  setDashboardPreset: (dashboardPreset) => set({ dashboardPreset }),

  selectedSector: null,
  setSelectedSector: (selectedSector) => set({ selectedSector }),

  watchlist: ['RELIANCE', 'TCS', 'INFY', 'HDFCBANK', 'ICICIBANK'],
  addToWatchlist: (s) => set((st) => ({ watchlist: [...new Set([...st.watchlist, s])] })),
  removeFromWatchlist: (s) => set((st) => ({ watchlist: st.watchlist.filter((x) => x !== s) })),

  newsCategory: 'actions',
  setNewsCategory: (newsCategory) => set({ newsCategory }),

  appearance: initialAppearance,
  setAppearance: (updates) => set((state) => {
    const appearance = { ...state.appearance, ...updates }
    applyAppearance(appearance)
    try {
      window.localStorage.setItem(APPEARANCE_STORAGE_KEY, JSON.stringify(appearance))
    } catch {
      // The selected appearance still applies for this session if storage is unavailable.
    }
    return { appearance }
  }),
}))
