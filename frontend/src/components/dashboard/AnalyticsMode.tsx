import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { RefreshCw, ShieldCheck, Users, Timer, MousePointerClick } from 'lucide-react'
import clsx from 'clsx'
import { fetchUserAnalytics } from '@/services/api'

export default function AnalyticsMode() {
  const [days, setDays] = useState(30)
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['user-analytics', days],
    queryFn: () => fetchUserAnalytics(days),
    refetchInterval: 30_000,
  })
  const metrics = [
    { label: 'Users', value: data?.summary.users ?? 0, icon: Users },
    { label: 'Sessions', value: data?.summary.sessions ?? 0, icon: Timer },
    { label: 'Avg. session', value: `${Math.round(data?.summary.average_session_seconds ?? 0)}s`, icon: Timer },
    { label: 'Consented sessions', value: data?.summary.consented_sessions ?? 0, icon: ShieldCheck },
  ]

  return (
    <div className="h-full overflow-y-auto p-6 space-y-5 animate-fade-in">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-text-primary">User analytics</h1>
          <p className="mt-1 text-xs text-text-muted">Authenticated users and consented product activity · last {days} days</p>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex rounded-md border border-border p-0.5" role="group" aria-label="Analytics period">
            {[7, 30, 90].map((period) => <button key={period} onClick={() => setDays(period)} aria-pressed={days === period}
              className={clsx('rounded px-3 py-1.5 text-xs', days === period ? 'bg-accent-dim text-accent' : 'text-text-muted hover:text-text-primary')}>{period}d</button>)}
          </div>
          <button onClick={() => refetch()} title="Refresh analytics" className="btn-ghost h-8 px-2"><RefreshCw size={13} /></button>
        </div>
      </header>

      <p className="rounded-md border border-accent/20 bg-accent-dim px-4 py-3 text-xs text-text-secondary">
        <ShieldCheck size={13} className="mr-1 inline text-accent" />IP prefixes are masked; no external geolocation lookup is used. Detailed activity is collected only with user consent.
      </p>
      {isError && <p className="text-sm text-bear">Analytics unavailable. Confirm PostgreSQL is running and this account is an administrator.</p>}

      <div className="grid grid-cols-2 xl:grid-cols-4 gap-3">
        {metrics.map(({ label, value, icon: Icon }) => <div key={label} className="stat-card">
          <div className="flex items-center justify-between"><span className="text-xs text-text-muted">{label}</span><Icon size={14} className="text-accent" /></div>
          <span className="text-2xl font-semibold text-text-primary">{isLoading ? '…' : value}</span>
        </div>)}
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-5">
        <section className="space-y-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-text-muted">Most used views</h2>
          <div className="overflow-x-auto rounded-lg border border-border">
            <table className="w-full text-xs">
              <thead className="bg-bg-100 text-text-muted"><tr><th className="px-3 py-2 text-left">View</th><th className="px-3 py-2 text-left">Dashboard</th><th className="px-3 py-2 text-right">Events</th></tr></thead>
              <tbody>{(data?.top_views ?? []).map((row, index) => <tr key={`${row.view}-${row.dashboard}-${index}`} className="border-t border-border/50">
                <td className="px-3 py-2 text-text-primary"><MousePointerClick size={12} className="mr-1 inline text-accent" />{row.view}</td>
                <td className="px-3 py-2 text-text-secondary">{row.dashboard ?? '—'}</td>
                <td className="px-3 py-2 text-right font-mono">{row.events}</td>
              </tr>)}</tbody>
            </table>
            {!isLoading && !data?.top_views.length && <p className="px-3 py-5 text-center text-xs text-text-muted">No consented activity recorded.</p>}
          </div>
        </section>

        <section className="space-y-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-text-muted">Recent sessions</h2>
          <div className="max-h-[420px] overflow-auto rounded-lg border border-border">
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-bg-100 text-text-muted"><tr><th className="px-3 py-2 text-left">User</th><th className="px-3 py-2 text-left">Started</th><th className="px-3 py-2 text-left">Duration</th><th className="px-3 py-2 text-left">Masked IP</th><th className="px-3 py-2 text-left">Consent</th></tr></thead>
              <tbody>{(data?.sessions ?? []).map((session) => {
                const end = session.ended_at ? new Date(session.ended_at) : new Date(session.last_seen_at)
                const duration = Math.max(0, Math.round((end.getTime() - new Date(session.started_at).getTime()) / 1000))
                return <tr key={session.session_id} className="border-t border-border/50">
                  <td className="px-3 py-2 text-text-primary">{session.email}</td>
                  <td className="px-3 py-2 text-text-secondary">{new Date(session.started_at).toLocaleString()}</td>
                  <td className="px-3 py-2 font-mono">{duration}s</td>
                  <td className="px-3 py-2 font-mono text-text-secondary">{session.ip_prefix ?? 'not collected'}</td>
                  <td className="px-3 py-2 text-text-secondary">{session.analytics_consent ? 'Yes' : 'No'}</td>
                </tr>
              })}</tbody>
            </table>
            {!isLoading && !data?.sessions.length && <p className="px-3 py-5 text-center text-xs text-text-muted">No sessions in this period.</p>}
          </div>
        </section>
      </div>
    </div>
  )
}