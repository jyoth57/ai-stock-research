import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { AlertCircle, ExternalLink, LoaderCircle, RefreshCw, Search } from 'lucide-react'
import { fetchNseEvents, type NewsCategory, type NseEvent } from '@/services/api'
import { useStore } from '@/store'

const CATEGORIES: Array<{ id: NewsCategory; label: string }> = [
  { id: 'actions', label: 'Corporate Actions' },
  { id: 'results', label: 'Upcoming Results' },
  { id: 'announcements', label: 'Announcements' },
]

function displayDate(value: string | null): string {
  if (!value) return 'Date unavailable'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? 'Date unavailable' : date.toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })
}

export function NewsFeed({ category, marketWide = false }: { category: NewsCategory; marketWide?: boolean }) {
  const [search, setSearch] = useState('')
  const { data, isLoading, isFetching, error, refetch } = useQuery({
    queryKey: ['nse-events', category, search],
    queryFn: () => fetchNseEvents(category, search.trim()),
    staleTime: 60_000,
    retry: 1,
  })

  const message = error && 'response' in error
    ? 'NSE event feed is unavailable. Try again later.'
    : error instanceof Error ? error.message : 'NSE event feed is unavailable.'

  return (
    <div className="flex min-h-0 flex-col">
      {marketWide && (
        <p className="mb-3 border-l-2 border-gold px-3 py-2 text-xs leading-5 text-text-secondary">
          NSE publishes this feed by company name, but the app has no verified ticker-to-company mapping. These are market-wide actions; use search to find a company or event.
        </p>
      )}

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <label className="relative min-w-[220px] flex-1">
          <Search size={13} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-text-muted" />
          <input
            aria-label="Search NSE events"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Search company or event"
            className="h-9 w-full border border-border bg-bg pl-8 pr-3 text-xs text-text-primary outline-none focus:border-accent"
          />
        </label>
        <button
          onClick={() => void refetch()}
          disabled={isFetching}
          title="Refresh feed"
          aria-label="Refresh feed"
          className="inline-flex h-9 w-9 items-center justify-center border border-border text-text-secondary hover:border-accent hover:text-accent disabled:opacity-50"
        >
          <RefreshCw size={14} className={isFetching ? 'animate-spin' : ''} />
        </button>
      </div>

      {data?.stale && (
        <p role="status" className="mb-3 border border-gold/30 bg-gold-dim px-3 py-2 text-xs text-text-primary">
          NSE could not refresh this feed. Showing cached data from {displayDate(data.fetched_at)}.
        </p>
      )}
      {error && !data && (
        <div role="alert" className="flex items-center gap-2 border border-bear/30 bg-bear-dim px-3 py-3 text-xs text-text-primary">
          <AlertCircle size={14} className="shrink-0" /> {message}
        </div>
      )}
      {isLoading && !data && (
        <div className="flex items-center justify-center gap-2 py-12 text-xs text-text-muted">
          <LoaderCircle size={14} className="animate-spin" /> Loading NSE filings…
        </div>
      )}

      {data && (
        <>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[10px] text-text-muted">
            <span>{data.total} records · Source: {data.source}</span>
            <span>Feed updated {displayDate(data.fetched_at)}</span>
          </div>
          <div className="overflow-x-auto border-y border-border">
            <table className="w-full min-w-[660px] border-collapse text-left text-xs">
              <thead className="bg-bg-100 text-[10px] uppercase text-text-muted">
                <tr>
                  <th className="px-3 py-2">Event</th>
                  <th className="px-3 py-2">Details</th>
                  <th className="px-3 py-2">Event date</th>
                  <th className="px-3 py-2">Filed</th>
                  <th className="px-3 py-2">Source</th>
                </tr>
              </thead>
              <tbody>
                {data.events.map((event) => <EventRow key={event.id} event={event} />)}
              </tbody>
            </table>
            {!data.events.length && (
              <p className="px-3 py-8 text-center text-xs text-text-muted">
                {search ? 'No matching filings.' : 'No records are currently available in this feed.'}
              </p>
            )}
          </div>
          <a href={data.source_url} target="_blank" rel="noreferrer" className="mt-2 inline-flex w-fit items-center gap-1 text-[10px] text-text-muted hover:text-accent">
            Open NSE source page <ExternalLink size={10} />
          </a>
        </>
      )}
    </div>
  )
}

function EventRow({ event }: { event: NseEvent }) {
  return (
    <tr className="border-t border-border/60 align-top hover:bg-surface-hover">
      <td className="max-w-[210px] px-3 py-2.5 font-medium text-text-primary">
        {event.link
          ? <a href={event.link} target="_blank" rel="noreferrer" className="inline-flex items-start gap-1 hover:text-accent">{event.title}<ExternalLink size={10} className="mt-0.5 shrink-0" /></a>
          : event.title}
      </td>
      <td className="max-w-[420px] px-3 py-2.5 text-text-secondary">{event.description || 'No description supplied by NSE.'}</td>
      <td className="whitespace-nowrap px-3 py-2.5 text-text-secondary">
        {event.event_date ? <>{event.event_date_label}: {displayDate(event.event_date)}</> : '—'}
      </td>
      <td className="whitespace-nowrap px-3 py-2.5 text-text-muted">{displayDate(event.published_at)}</td>
      <td className="whitespace-nowrap px-3 py-2.5 text-text-muted">NSE</td>
    </tr>
  )
}

export default function NewsMode() {
  const { newsCategory, setNewsCategory } = useStore()
  return (
    <div className="h-full overflow-y-auto px-6 py-6 lg:px-8">
      <header className="mb-5 flex flex-wrap items-end justify-between gap-3 border-b border-border pb-4">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-accent">Exchange filings</p>
          <h1 className="mt-1 text-xl font-semibold text-text-primary">News & Events</h1>
          <p className="mt-1 text-xs text-text-muted">Official NSE filings. Event dates and filing timestamps are shown separately.</p>
        </div>
        <nav aria-label="News categories" className="flex flex-wrap gap-1 border-b border-border">
          {CATEGORIES.map(({ id, label }) => (
            <button
              key={id}
              onClick={() => setNewsCategory(id)}
              aria-current={newsCategory === id ? 'page' : undefined}
              className={`border-b-2 px-3 py-2 text-xs transition-colors ${newsCategory === id ? 'border-accent text-accent' : 'border-transparent text-text-muted hover:text-text-primary'}`}
            >
              {label}
            </button>
          ))}
        </nav>
      </header>
      <NewsFeed category={newsCategory} />
    </div>
  )
}