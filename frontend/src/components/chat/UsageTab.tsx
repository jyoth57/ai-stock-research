import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { RefreshCw } from 'lucide-react'
import clsx from 'clsx'
import { fetchChatUsage } from '@/services/api'

export default function UsageTab() {
  const [days, setDays] = useState(30)
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ['chat-usage', days],
    queryFn: () => fetchChatUsage(days),
    refetchInterval: 30_000,
  })
  const summary = data?.summary
  const formatCost = (value: number | null | undefined) => value == null ? '—' : `$${value.toFixed(6)}`
  const cards = [
    { label: 'Requests', value: summary?.requests.toLocaleString() ?? '—' },
    { label: 'Input tokens', value: summary?.input_tokens.toLocaleString() ?? '—' },
    { label: 'Output tokens', value: summary?.output_tokens.toLocaleString() ?? '—' },
    { label: 'Model cost (USD)', value: data?.pricing_configured ? formatCost(summary?.total_cost_usd) : 'Not configured' },
  ]

  return (
    <div className="flex-1 overflow-y-auto p-6 space-y-5 animate-fade-in">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h3 className="text-lg font-semibold text-text-primary">Model usage</h3>
          <p className="mt-1 text-xs text-text-muted">{data?.watsonx_model ?? 'Configured model'} · last {days} days</p>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex items-center rounded-md border border-border p-0.5" role="group" aria-label="Usage period">
            {[7, 30, 90].map((period) => (
              <button key={period} onClick={() => setDays(period)} aria-pressed={days === period}
                className={clsx('rounded px-3 py-1.5 text-xs', days === period ? 'bg-accent-dim text-accent' : 'text-text-muted hover:text-text-primary')}>
                {period}d
              </button>
            ))}
          </div>
          <button onClick={() => refetch()} title="Refresh usage" className="btn-ghost h-8 px-2"><RefreshCw size={13} /></button>
        </div>
      </div>

      {isError && <p className="text-sm text-bear">Usage data could not be loaded.</p>}
      <div className="grid grid-cols-2 xl:grid-cols-4 gap-3">
        {cards.map(({ label, value }) => (
          <div key={label} className="stat-card">
            <span className="text-xs text-text-muted">{label}</span>
            <span className="text-lg font-semibold text-text-primary">{isLoading ? '…' : value}</span>
          </div>
        ))}
      </div>

      {!data?.pricing_configured && (
        <div className="rounded-md border border-gold/20 bg-gold-dim px-4 py-3 text-xs text-text-secondary">
          Token usage is recorded. Configure model input/output rates per 1M tokens in local environment settings to calculate cost; no price is assumed.
        </div>
      )}

      <section className="space-y-2">
        <h4 className="text-xs font-semibold uppercase tracking-wider text-text-muted">By model</h4>
        <div className="overflow-x-auto rounded-lg border border-border">
          <table className="w-full text-xs">
            <thead className="bg-bg-100 text-text-muted">
              <tr>{['Provider', 'Model', 'Requests', 'Input', 'Output', 'Cost (USD)'].map((heading) => <th key={heading} className="px-3 py-2 text-left font-medium">{heading}</th>)}</tr>
            </thead>
            <tbody>{(data?.models ?? []).map((model) => (
              <tr key={`${model.provider}-${model.model}`} className="border-t border-border/50">
                <td className="px-3 py-2 text-text-secondary">{model.provider}</td>
                <td className="px-3 py-2 font-mono text-text-primary">{model.model}</td>
                <td className="px-3 py-2 font-mono">{model.requests}</td>
                <td className="px-3 py-2 font-mono">{model.input_tokens.toLocaleString()}</td>
                <td className="px-3 py-2 font-mono">{model.output_tokens.toLocaleString()}</td>
                <td className="px-3 py-2 font-mono">{data?.pricing_configured ? formatCost(model.total_cost_usd) : '—'}</td>
              </tr>
            ))}</tbody>
          </table>
          {!isLoading && !data?.models.length && <div className="px-3 py-5 text-center text-xs text-text-muted">No requests in this period.</div>}
        </div>
      </section>

      <section className="space-y-2">
        <h4 className="text-xs font-semibold uppercase tracking-wider text-text-muted">Recent requests</h4>
        <div className="overflow-x-auto rounded-lg border border-border">
          <table className="w-full text-xs">
            <thead className="bg-bg-100 text-text-muted">
              <tr>{['Time', 'Model', 'Status', 'Input', 'Output', 'Cost (USD)', 'Duration'].map((heading) => <th key={heading} className="px-3 py-2 text-left font-medium">{heading}</th>)}</tr>
            </thead>
            <tbody>{(data?.records ?? []).map((record, index) => (
              <tr key={`${record.created_at}-${index}`} className="border-t border-border/50">
                <td className="px-3 py-2 text-text-secondary">{new Date(record.created_at).toLocaleString()}</td>
                <td className="px-3 py-2 font-mono text-text-primary">{record.model}</td>
                <td className="px-3 py-2 text-text-secondary">{record.status}</td>
                <td className="px-3 py-2 font-mono">{record.input_tokens.toLocaleString()}</td>
                <td className="px-3 py-2 font-mono">{record.output_tokens.toLocaleString()}</td>
                <td className="px-3 py-2 font-mono">{data?.pricing_configured ? formatCost(record.total_cost_usd) : '—'}</td>
                <td className="px-3 py-2 font-mono">{record.duration_ms.toLocaleString()} ms</td>
              </tr>
            ))}</tbody>
          </table>
          {!isLoading && !data?.records.length && <div className="px-3 py-5 text-center text-xs text-text-muted">No requests in this period.</div>}
        </div>
      </section>
    </div>
  )
}