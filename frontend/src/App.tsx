import { useEffect } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useStore } from '@/store'
import { fetchAuthMe, fetchAuthStatus, postAnalyticsEvent, postAuthHeartbeat, postAuthLogout } from '@/services/api'
import TopBar from '@/components/layout/TopBar'
import Sidebar from '@/components/layout/Sidebar'
import RightPanel from '@/components/layout/RightPanel'
import CommandPalette from '@/components/shared/CommandPalette'
import HomeMode      from '@/components/home/HomeMode'
import ChatMode      from '@/components/chat/ChatMode'
import DashboardMode from '@/components/dashboard/DashboardMode'
import ExplorerMode  from '@/components/explorer/ExplorerMode'
import WorkbenchMode from '@/components/workbench/WorkbenchMode'
import AnalyticsMode from '@/components/dashboard/AnalyticsMode'
import LoginScreen from '@/components/auth/LoginScreen'
import PlansMode from '@/components/billing/PlansMode'
import NewsMode from '@/components/news/NewsMode'

export default function App() {
  const { mode, sidebarOpen, toggleSidebar, activeDashboard, selectedStock } = useStore()
  const { data: authStatus, isLoading: authStatusLoading } = useQuery({
    queryKey: ['auth-status'],
    queryFn: fetchAuthStatus,
    staleTime: 60_000,
  })
  const authRequired = authStatus?.required ?? false
  const { data: authUser, isLoading: authUserLoading } = useQuery({
    queryKey: ['auth-me'],
    queryFn: fetchAuthMe,
    enabled: authRequired,
    retry: false,
  })

  useEffect(() => {
    if (!authUser?.analytics_consent) return
    void postAnalyticsEvent({
      event_type: 'view',
      view: mode,
      dashboard: mode === 'dashboard' ? activeDashboard : undefined,
      symbol: selectedStock ?? undefined,
    }).catch(() => undefined)
  }, [authUser?.analytics_consent, mode, activeDashboard, selectedStock])

  useEffect(() => {
    if (!authUser?.analytics_consent) return
    const timer = window.setInterval(() => { void postAuthHeartbeat().catch(() => undefined) }, 60_000)
    return () => window.clearInterval(timer)
  }, [authUser?.analytics_consent])

  useEffect(() => {
    const mobileViewport = window.matchMedia('(max-width: 767px)')
    const collapseSidebar = () => {
      const state = useStore.getState()
      if (mobileViewport.matches && state.sidebarOpen) state.toggleSidebar()
    }
    collapseSidebar()
    mobileViewport.addEventListener('change', collapseSidebar)
    return () => mobileViewport.removeEventListener('change', collapseSidebar)
  }, [])

  if (authStatusLoading || (authRequired && authUserLoading)) {
    return <div className="flex h-screen items-center justify-center bg-bg text-sm text-text-muted">Checking sign-in…</div>
  }

  if (authRequired && !authUser) {
    return <LoginScreen status={authStatus!} />
  }

  const logout = async () => {
    try { await postAuthLogout() } finally { window.location.reload() }
  }

  return (
    <div className="app-shell flex flex-col h-screen overflow-hidden bg-bg">
      <TopBar authUser={authUser} onLogout={authUser ? logout : undefined} />

      <div className="flex flex-1 overflow-hidden">
        {/* Left sidebar */}
        <Sidebar showAdmin={authUser?.role === 'admin'} />

        {/* Toggle sidebar handle */}
        <button
          onClick={toggleSidebar}
          className="w-1 hover:w-2 bg-transparent hover:bg-accent/30 transition-all cursor-col-resize flex-shrink-0"
          title={sidebarOpen ? 'Collapse sidebar' : 'Expand sidebar'}
        />

        {/* Main content */}
        <main className="flex-1 overflow-hidden relative">
          {mode === 'home'      && <HomeMode />}
          {mode === 'chat'      && <ChatMode />}
          {mode === 'dashboard' && <DashboardMode />}
          {mode === 'explorer'  && <ExplorerMode />}
          {mode === 'workbench' && <WorkbenchMode />}
          {mode === 'analytics' && authUser?.role === 'admin' && <AnalyticsMode />}
          {mode === 'plans' && <PlansMode currentPlan={authUser?.plan ?? 'discover'} email={authUser?.email} />}
          {mode === 'news' && <NewsMode />}
        </main>

        {/* Right context panel */}
        <RightPanel />
      </div>

      {/* Command Palette (global overlay) */}
      <CommandPalette />
    </div>
  )
}
