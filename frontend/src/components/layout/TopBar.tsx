import { useState, useEffect, useRef } from 'react'
import { createPortal } from 'react-dom'
import { Search, Bot, LayoutDashboard, FlaskConical, TrendingUp, Command, Star, Settings, LogOut, CreditCard, Sun, Moon, X } from 'lucide-react'
import { useStore, type AccentPalette, type AppearanceTheme } from '@/store'
import { fetchSymbolDirectory, type StockSymbolOption } from '@/services/api'
import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'

const PLACEHOLDERS = [
  'Ask AI anything about the market…',
  'Which stocks moved >8% last week?',
  'Find breakouts with volume spike…',
  'Compare RELIANCE and TCS…',
  'Show sector rotation heatmap…',
  'Stocks similar to Suzlon before rally…',
]

const ACCENTS: Array<{ id: AccentPalette; label: string; color: string }> = [
  { id: 'jade', label: 'Jade', color: '#45dcab' },
  { id: 'cyan', label: 'Lagoon', color: '#38c2d7' },
  { id: 'saffron', label: 'Saffron', color: '#eeae3d' },
  { id: 'coral', label: 'Coral', color: '#f47064' },
  { id: 'orchid', label: 'Orchid', color: '#ae89ee' },
]

export default function TopBar({ authUser, onLogout }: {
  authUser?: { display_name: string; email: string; role: 'admin' | 'user'; plan?: string }
  onLogout?: () => void
}) {
  const { setCommandPaletteOpen, setMode, mode, appearance, setAppearance } = useStore()
  const [placeholder, setPlaceholder] = useState(PLACEHOLDERS[0])
  const [query, setQuery] = useState('')
  const [showSuggestions, setShowSuggestions] = useState(false)
  const [appearanceOpen, setAppearanceOpen] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)

  const { data: symbols = [] } = useQuery<StockSymbolOption[]>({
    queryKey: ['symbols', 'directory'],
    queryFn: fetchSymbolDirectory,
    staleTime: Infinity,
  })

  // Rotate placeholder
  useEffect(() => {
    let i = 0
    const t = setInterval(() => { i = (i + 1) % PLACEHOLDERS.length; setPlaceholder(PLACEHOLDERS[i]) }, 4000)
    return () => clearInterval(t)
  }, [])

  // ⌘K shortcut
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'k') { e.preventDefault(); setCommandPaletteOpen(true) }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [setCommandPaletteOpen])

  const filteredSymbols = query.length >= 1
    ? symbols.filter((item) =>
      item.display_symbol.toUpperCase().startsWith(query.toUpperCase()) ||
      item.company_name.toUpperCase().includes(query.toUpperCase())
    ).slice(0, 8)
    : []

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    if (!query.trim()) return
    setShowSuggestions(false)
    const match = symbols.find((item) =>
      item.display_symbol.toUpperCase() === query.trim().toUpperCase() ||
      (item.exchange === 'NSE' && item.symbol === query.trim().toUpperCase())
    )
    if (match) {
      useStore.getState().setSelectedStock(match.symbol)
    } else {
      useStore.getState().addMessage({ id: Date.now().toString(), role: 'user', content: query, timestamp: new Date() })
      setMode('chat')
    }
    setQuery('')
  }

  const navItems = [
    { id: 'home',      label: 'Home',       icon: LayoutDashboard },
    { id: 'chat',      label: 'AI Chat',    icon: Bot },
    { id: 'dashboard', label: 'Dashboard',  icon: TrendingUp },
    { id: 'explorer',  label: 'Explorer',   icon: Star },
    { id: 'workbench', label: 'Workbench',  icon: FlaskConical },
    { id: 'plans',     label: 'Plans',      icon: CreditCard },
  ] as const

  return (
    <>
    <header className="relative h-14 glass-heavy border-b border-border flex items-center gap-3 px-4 z-50 flex-shrink-0">
      {/* Logo */}
      <div className="flex items-center gap-2 w-52 flex-shrink-0">
        <div className="w-7 h-7 rounded-lg bg-accent flex items-center justify-center shadow-accent">
          <TrendingUp size={14} className="text-white" />
        </div>
        <span className="font-semibold text-sm text-text-primary">QuantAI</span>
        <span className="text-text-muted text-xs ml-1 hidden xl:block">Research</span>
      </div>

      {/* Nav pills */}
      <nav className="hidden md:flex items-center gap-1">
        {navItems.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            onClick={() => setMode(id)}
            className={clsx(
              'flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-medium transition-all',
              mode === id
                ? 'bg-accent-dim text-accent'
                : 'text-text-secondary hover:text-text-primary hover:bg-surface-hover'
            )}
          >
            <Icon size={13} />
            {label}
          </button>
        ))}
      </nav>

      {/* Global search */}
      <form onSubmit={handleSubmit} className="flex-1 max-w-xl mx-auto relative">
        <div className="relative flex items-center">
          <Search size={14} className="absolute left-3 text-text-muted pointer-events-none" />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => { setQuery(e.target.value); setShowSuggestions(true) }}
            onBlur={() => setTimeout(() => setShowSuggestions(false), 150)}
            onFocus={() => setShowSuggestions(true)}
            placeholder={placeholder}
            className="w-full bg-surface pl-9 pr-24 py-2 rounded-lg text-sm text-text-primary
                       placeholder:text-text-muted border border-border focus:border-accent
                       focus:ring-1 focus:ring-accent/30 outline-none transition-all"
          />
          <div className="absolute right-3 flex items-center gap-1 text-text-muted">
            <kbd className="glass text-xs px-1.5 py-0.5 rounded font-mono">⌘K</kbd>
          </div>
        </div>

        {/* Autocomplete dropdown */}
        {showSuggestions && filteredSymbols.length > 0 && (
          <div className="absolute top-full mt-1 left-0 right-0 glass-heavy rounded-lg border border-border overflow-hidden z-50 animate-fade-in">
            {filteredSymbols.map((item) => (
              <button
                key={item.symbol}
                onMouseDown={() => { useStore.getState().setSelectedStock(item.symbol); setQuery(''); setShowSuggestions(false) }}
                className="w-full text-left px-4 py-2.5 text-sm flex items-center gap-3 hover:bg-surface-hover transition-colors"
              >
                <TrendingUp size={12} className="text-accent flex-shrink-0" />
                <span className="text-text-primary font-medium">{item.display_symbol}</span>
                <span className="truncate text-xs text-text-muted">{item.company_name}</span>
                <span className="ml-auto text-xs text-text-muted">{item.exchange}</span>
              </button>
            ))}
            <div className="border-t border-border px-4 py-2 text-xs text-text-muted flex items-center gap-1">
              <Bot size={11} /> Press Enter to ask AI
            </div>
          </div>
        )}
      </form>

      {/* Right actions */}
      <div className="flex items-center gap-2 ml-auto flex-shrink-0">
        <button onClick={() => setCommandPaletteOpen(true)} className="btn-ghost flex items-center gap-1.5">
          <Command size={14} />
          <span className="hidden xl:block text-xs">Palette</span>
        </button>
        <button
          onClick={() => setAppearanceOpen((open) => !open)}
          className="btn-ghost"
          aria-label="Appearance settings"
          aria-haspopup="dialog"
          aria-expanded={appearanceOpen}
          title="Appearance settings"
        >
          <Settings size={14} />
        </button>
        {authUser ? (
          <div className="flex items-center gap-2">
            <div className="hidden xl:block text-right">
              <p className="text-xs font-medium text-text-primary">{authUser.display_name}</p>
              <p className="text-[10px] text-text-muted">{authUser.plan ?? 'discover'} · {authUser.role}</p>
            </div>
            <button onClick={onLogout} title={`Sign out ${authUser.email}`} className="btn-ghost h-8 px-2"><LogOut size={14} /></button>
          </div>
        ) : (
          <div className="flex items-center gap-2 glass px-3 py-1.5 rounded-lg text-xs text-text-muted">
            <div className="w-6 h-6 rounded-full bg-accent flex items-center justify-center text-xs font-bold text-white">G</div>
            Guest
          </div>
        )}
      </div>

    </header>
    {appearanceOpen && createPortal(
        <section role="dialog" aria-label="Appearance settings" className="appearance-popover fixed right-3 top-16 z-[70] w-[min(20rem,calc(100vw-1.5rem))] border border-border p-4 text-text-primary backdrop-blur-xl">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <p className="text-sm font-semibold">Appearance</p>
              <p className="mt-0.5 text-[11px] text-text-muted">Personalize your research desk</p>
            </div>
            <button onClick={() => setAppearanceOpen(false)} className="btn-ghost h-8 w-8 p-0" aria-label="Close appearance settings"><X size={14} /></button>
          </div>

          <div>
            <p className="mb-2 text-[10px] font-semibold uppercase tracking-wider text-text-muted">Canvas</p>
            <div className="grid grid-cols-2 gap-2">
              {([
                { id: 'night', label: 'Night', icon: Moon },
                { id: 'day', label: 'Day', icon: Sun },
              ] as const).map(({ id, label, icon: Icon }) => (
                <button
                  key={id}
                  onClick={() => setAppearance({ theme: id as AppearanceTheme })}
                  aria-pressed={appearance.theme === id}
                  className={`flex h-10 items-center justify-center gap-2 border text-xs transition-colors ${appearance.theme === id ? 'border-accent bg-accent-dim text-accent' : 'border-border text-text-secondary hover:border-border-bright'}`}
                >
                  <Icon size={13} /> {label}
                </button>
              ))}
            </div>
          </div>

          <div className="mt-4">
            <p className="mb-2 text-[10px] font-semibold uppercase tracking-wider text-text-muted">Signal color</p>
            <div className="flex items-center justify-between gap-2">
              {ACCENTS.map(({ id, label, color }) => (
                <button
                  key={id}
                  onClick={() => setAppearance({ accent: id })}
                  aria-label={`${label} accent`}
                  aria-pressed={appearance.accent === id}
                  title={label}
                  className={`flex h-9 w-9 items-center justify-center rounded-full border-2 transition-transform hover:scale-110 ${appearance.accent === id ? 'border-text-primary scale-110' : 'border-transparent'}`}
                >
                  <span className="h-5 w-5 rounded-full" style={{ backgroundColor: color }} />
                </button>
              ))}
            </div>
          </div>
          <p className="mt-3 text-[10px] text-text-muted">Saved on this device.</p>
        </section>,
        document.body,
      )}
    </>
  )
}
