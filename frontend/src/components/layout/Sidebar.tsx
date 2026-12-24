import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import {
  TrendingUp, BarChart3, AlertTriangle, Layers, Star, BookOpen,
  ChevronRight, Activity, Zap, Shield, DollarSign, Newspaper,
  Building2, Search, SlidersHorizontal, Bot, FlaskConical, CreditCard,
} from 'lucide-react'
import { useStore } from '@/store'
import type { NewsCategory } from '@/services/api'
import { fetchScan } from '@/services/api'
import clsx from 'clsx'

interface ModuleItem {
  label: string
  icon: React.ElementType
  badge?: string
  badgeColor?: string
  action?: () => void
  unavailableReason?: string
}

interface Module {
  id: string
  label: string
  icon: React.ElementType
  items: ModuleItem[]
}

export default function Sidebar({ showAdmin = false }: { showAdmin?: boolean }) {
  const { sidebarOpen, toggleSidebar, setMode, setActiveDashboard, setDashboardPreset, setSelectedSector, setSelectedStock, watchlist, setNewsCategory } = useStore()
  const [expanded, setExpanded] = useState<Set<string>>(new Set(['signals', 'watchlist']))
  const [moduleSearch, setModuleSearch] = useState('')
  const { data: scan = [], isLoading: scanLoading } = useQuery({
    queryKey: ['scan', {}],
    queryFn: () => fetchScan(),
    staleTime: 60_000,
  })
  const count = (predicate: (row: Record<string, unknown>) => boolean) =>
    scanLoading ? undefined : String(scan.filter(predicate).length)

  const openDashboard = (dashboard: string, preset: string | null = null) => {
    setActiveDashboard(dashboard)
    setDashboardPreset(preset)
    setMode('dashboard')
    if (window.matchMedia('(max-width: 767px)').matches && sidebarOpen) toggleSidebar()
  }

  const sectorAliases: Record<string, string> = {
    Infra: 'Infrastructure',
    Renewable: 'Renewable Energy',
  }

  const toggle = (id: string) =>
    setExpanded((p) => { const n = new Set(p); n.has(id) ? n.delete(id) : n.add(id); return n })

  const modules: Module[] = [
    {
      id: 'signals',
      label: 'Signals',
      icon: Zap,
      items: [
        { label: 'Momentum Scan', icon: TrendingUp, badge: count((row) => Number(row.momentum_score) >= 40), badgeColor: 'bull', action: () => openDashboard('momentum') },
        { label: 'Volume Spikes', icon: BarChart3, badge: count((row) => Boolean(row.volume_spike)), badgeColor: 'accent', action: () => openDashboard('volume') },
        { label: 'Breakouts', icon: Activity, badge: count((row) => Boolean(row.breakout)), badgeColor: 'gold', action: () => openDashboard('breakout') },
        { label: 'Big Movers >8%', icon: AlertTriangle, badge: count((row) => Boolean(row.big_mover)), badgeColor: 'bear', action: () => openDashboard('movers') },
      ],
    },
    {
      id: 'watchlist',
      label: 'Watchlist',
      icon: Star,
      items: watchlist.map((s) => ({
        label: s,
        icon: TrendingUp,
        action: () => setSelectedStock(s),
      })),
    },
    {
      id: 'technical',
      label: 'Technical',
      icon: Activity,
      items: [
        { label: 'RSI Oversold', icon: SlidersHorizontal, action: () => openDashboard('deepscan', 'rsi_oversold') },
        { label: '52-Week Highs', icon: TrendingUp, action: () => openDashboard('deepscan', 'near_52w_high') },
        { label: 'Golden Cross', icon: Layers, action: () => openDashboard('deepscan', 'golden_cross') },
        { label: 'Death Cross', icon: Layers, action: () => openDashboard('deepscan', 'death_cross') },
      ],
    },
    {
      id: 'fundamentals',
      label: 'Fundamentals',
      icon: DollarSign,
      items: [
        { label: 'High ROE', icon: Shield, unavailableReason: 'Financial statement provider is not connected' },
        { label: 'Low Debt', icon: Shield, unavailableReason: 'Financial statement provider is not connected' },
        { label: 'PAT Growth >25%', icon: TrendingUp, unavailableReason: 'Financial statement provider is not connected' },
        { label: 'Revenue CAGR', icon: BarChart3, unavailableReason: 'Financial statement provider is not connected' },
      ],
    },
    {
      id: 'sectors',
      label: 'Sectors',
      icon: Building2,
      items: [
        ...['IT', 'Banking', 'FMCG', 'Auto', 'Pharma', 'Infra', 'Renewable', 'Defence'].map((sector) => ({
          label: sector,
          icon: Layers,
          action: () => {
            setSelectedSector(sectorAliases[sector] ?? sector)
            openDashboard('sectors')
          },
        })),
      ],
    },
    {
      id: 'research',
      label: 'Saved Research',
      icon: BookOpen,
      items: [
        { label: 'My Screens', icon: Search, action: () => openDashboard('deepscan') },
        { label: 'AI Reports', icon: Bot, action: () => setMode('chat') },
        { label: 'Notebooks', icon: FlaskConical, action: () => setMode('workbench') },
        { label: 'Saved Queries', icon: BookOpen, action: () => setMode('workbench') },
      ],
    },
    {
      id: 'billing',
      label: 'Plan & Billing',
      icon: CreditCard,
      items: [{ label: 'View entitlements', icon: Shield, action: () => setMode('plans') }],
    },
    {
      id: 'news',
      label: 'News & Events',
      icon: Newspaper,
      items: [
        ...([
          { label: 'Corporate Actions', category: 'actions', icon: Building2 },
          { label: 'Upcoming Results', category: 'results', icon: AlertTriangle },
          { label: 'NSE Announcements', category: 'announcements', icon: Newspaper },
        ] as const).map(({ label: itemLabel, category, icon }) => ({
          label: itemLabel,
          icon,
          action: () => {
            setNewsCategory(category as NewsCategory)
            setMode('news')
          },
        })),
      ],
    },
  ]

  if (showAdmin) {
    modules.push({
      id: 'admin-analytics',
      label: 'Admin Analytics',
      icon: Shield,
      items: [{ label: 'Users & Sessions', icon: Activity, action: () => setMode('analytics') }],
    })
  }

  const searchTerm = moduleSearch.trim().toLowerCase()
  const visibleModules = searchTerm
    ? modules.flatMap((module) => {
      const moduleMatches = module.label.toLowerCase().includes(searchTerm)
      const matchingItems = module.items.filter((item) => item.label.toLowerCase().includes(searchTerm))
      return moduleMatches || matchingItems.length
        ? [{ ...module, items: moduleMatches ? module.items : matchingItems }]
        : []
    })
    : modules

  if (!sidebarOpen) {
    return (
      <aside className="w-14 flex flex-col items-center py-4 gap-3 border-r border-border flex-shrink-0">
        {visibleModules.map(({ id, icon: Icon }) => (
          <button key={id} title={id} aria-label={`Expand ${id}`} onClick={() => { setExpanded((current) => new Set(current).add(id)); toggleSidebar() }} className="p-2 rounded-lg text-text-muted hover:text-accent hover:bg-accent-dim transition-colors">
            <Icon size={16} />
          </button>
        ))}
      </aside>
    )
  }

  return (
    <aside className="w-56 flex flex-col border-r border-border flex-shrink-0 overflow-hidden">
      {/* Module search */}
      <div className="px-3 py-3 border-b border-border flex-shrink-0">
        <div className="relative flex items-center">
          <Search size={12} className="absolute left-2.5 text-text-muted" />
          <input
            value={moduleSearch}
            onChange={(event) => setModuleSearch(event.target.value)}
            placeholder="Filter modules…"
            className="w-full bg-bg-100 pl-7 pr-3 py-1.5 rounded-md text-xs text-text-primary
                       placeholder:text-text-muted border border-border focus:border-accent outline-none"
          />
        </div>
      </div>

      {/* Scrollable modules */}
      <div className="flex-1 overflow-y-auto py-2">
        {visibleModules.map(({ id, label, icon: Icon, items }) => (
          <div key={id} className="mb-1">
            {/* Module header */}
            <button
              onClick={() => toggle(id)}
              className="w-full flex items-center gap-2 px-3 py-2 hover:bg-surface-hover transition-colors group"
            >
              <Icon size={13} className="text-text-muted group-hover:text-accent transition-colors flex-shrink-0" />
              <span className="text-xs font-medium text-text-secondary flex-1 text-left">{label}</span>
              <ChevronRight
                size={12}
                className={clsx('text-text-muted transition-transform', (expanded.has(id) || searchTerm) && 'rotate-90')}
              />
            </button>

            {/* Module items */}
            {(expanded.has(id) || searchTerm) && (
              <div className="animate-fade-in">
                {items.map(({ label: itemLabel, icon: ItemIcon, badge, badgeColor, action, unavailableReason }) => (
                  <button
                    key={itemLabel}
                    onClick={action}
                    disabled={!action}
                    title={unavailableReason}
                    aria-disabled={!action}
                    className={clsx(
                      'w-full flex items-center gap-2 pl-8 pr-3 py-1.5 transition-colors group text-left',
                      action ? 'hover:bg-surface-hover cursor-pointer' : 'cursor-not-allowed opacity-40'
                    )}
                  >
                    <ItemIcon size={11} className="text-text-muted group-hover:text-text-secondary flex-shrink-0" />
                    <span className="text-xs text-text-muted group-hover:text-text-primary flex-1 text-left truncate">
                      {itemLabel}
                    </span>
                    {badge && (
                      <span className={clsx(
                        'text-xs px-1.5 py-0.5 rounded-full font-medium flex-shrink-0',
                        badgeColor === 'bull'   && 'bg-bull-dim text-bull',
                        badgeColor === 'bear'   && 'bg-bear-dim text-bear',
                        badgeColor === 'accent' && 'bg-accent-dim text-accent',
                        badgeColor === 'gold'   && 'bg-gold-dim text-gold',
                        !badgeColor            && 'bg-surface text-text-muted',
                      )}>
                        {badge}
                      </span>
                    )}
                  </button>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Footer quick actions */}
      <div className="border-t border-border p-3 flex gap-2 flex-shrink-0">
        <button onClick={() => setMode('chat')} className="flex-1 flex items-center justify-center gap-1.5 py-1.5 rounded-md bg-accent-dim text-accent text-xs font-medium hover:bg-accent hover:text-white transition-all">
          <Bot size={12} /> Ask AI
        </button>
        <button onClick={() => setMode('workbench')} className="flex-1 flex items-center justify-center gap-1.5 py-1.5 rounded-md bg-surface text-text-secondary text-xs font-medium hover:bg-surface-hover transition-all">
          <FlaskConical size={12} /> Lab
        </button>
      </div>
    </aside>
  )
}
