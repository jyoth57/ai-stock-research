import axios from 'axios'

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api',
  timeout: 60_000,
  withCredentials: true,
})

// ── Screener ──────────────────────────────────────────────────────────────
export const fetchScan = (params?: Record<string, unknown>) =>
  api.get('/screener/scan', { params }).then((r) => r.data)

export const fetchExtendedScan = (params?: Record<string, unknown>) =>
  api.get('/screener/scan/extended', { params }).then((r) => r.data)

// ── Downloader ────────────────────────────────────────────────────────────
export const fetchUniverses = () =>
  api.get('/downloader/universes').then((r) => r.data)

export const startDownload = (payload: {
  universes: string[]
  exchanges: string[]
  start: string
  end?: string
  interval: string
  rebuild_db: boolean
  automatic_updates: boolean
}) => api.post('/downloader/start', payload).then((r) => r.data)

export const fetchDownloadStatus = () =>
  api.get('/downloader/status').then((r) => r.data)

export const cancelDownload = () =>
  api.post('/downloader/cancel').then((r) => r.data)

export const fetchDownloadCoverage = (search = '', exchange = '', offset = 0) => api.get('/downloader/coverage', { params: { search, exchange: exchange || undefined, offset } }).then((r) => r.data as {
  exchanges: { exchange: string; symbols: number; first_date: string; last_date: string; last_checked_at: string; last_modified_at: string | null; candles: number }[]
  assets: { exchange: string; symbol: string; first_date: string; last_date: string; candle_count: number; last_checked_at: string; last_modified_at: string | null; last_inserted: number; last_updated: number }[]
  total: number
  offset: number
})

export const fetchDownloadSchedule = () => api.get('/downloader/schedule').then((r) => r.data as {
  enabled: boolean; configured: boolean; time_ist: string; last_attempted_date: string | null; exchanges?: string[]
})

export const setDownloadSchedule = (enabled: boolean) => api.put('/downloader/schedule', { enabled }).then((r) => r.data)

// ── Market overview ───────────────────────────────────────────────────────
export const fetchMarketOverview = () =>
  api.get('/market/overview').then((r) => r.data)

export const fetchSectorData = () =>
  api.get('/market/sectors').then((r) => r.data)

// ── Stock detail ──────────────────────────────────────────────────────────
export const fetchOHLCV = (symbol: string) =>
  api.get(`/stocks/${symbol}/ohlcv`).then((r) => r.data)

export const fetchStockSignals = (symbol: string) =>
  api.get(`/stocks/${symbol}/signals`).then((r) => r.data)

// ── AI Chat ───────────────────────────────────────────────────────────────
export const postChat = (question: string, history: { role: string; content: string }[]) =>
  api.post('/chat', { question, history }).then((r) => r.data as {
    answer: string
    data: Record<string, unknown>[]
    charts: unknown[]
    usage?: Record<string, unknown>
  })

export const fetchChatUsage = (days: number) =>
  api.get('/chat/usage', { params: { days } }).then((r) => r.data as {
    period_days: number
    pricing_configured: boolean
    watsonx_model: string
    summary: {
      requests: number
      input_tokens: number
      output_tokens: number
      total_tokens: number
      total_cost_usd: number | null
      priced_requests: number
      average_duration_ms: number
    }
    models: Array<{
      provider: string
      model: string
      requests: number
      input_tokens: number
      output_tokens: number
      total_tokens: number
      total_cost_usd: number | null
    }>
    records: Array<{
      created_at: string
      provider: string
      model: string
      input_tokens: number
      output_tokens: number
      total_tokens: number
      total_cost_usd: number | null
      usage_source: string
      status: string
      duration_ms: number
    }>
  })

export const fetchChatStatus = () =>
  api.get('/chat/status').then((r) => r.data as {
    provider: string
    model: string
    configured: boolean
    mode: 'model_configured' | 'model_error' | 'local_fallback'
    last_request_failed: boolean
    last_error_code: string | null
    last_error_hint: string | null
    reason: string | null
  })

export interface AuthStatus {
  required: boolean
  configured: boolean
  database_ready: boolean
  provider: string
  missing_fields: string[]
  analytics_policy: string
}

export const fetchAuthStatus = () =>
  api.get('/auth/status').then((r) => r.data as AuthStatus)

export interface AuthUser {
  email: string
  display_name: string
  role: 'admin' | 'user'
  analytics_consent: boolean
  plan: 'discover' | 'edge' | 'intelligence'
  billing_period: string
  plan_status: string
  plan_expires_at: string | null
}

export const fetchAuthMe = () =>
  api.get('/auth/me').then((r) => r.data as AuthUser)

export interface PlanFeature {
  id: string
  label: string
  available: boolean
  included: boolean
}

export interface BillingPlan {
  id: 'discover' | 'edge' | 'intelligence'
  name: string
  subtitle: string
  features: PlanFeature[]
  checkout_options: { monthly: boolean; annual: boolean; one_time: boolean }
  prices: Partial<Record<'monthly' | 'annual' | 'one_time', { amount: number; currency: string }>>
}

export const fetchBillingPlans = () =>
  api.get('/billing/plans').then((r) => r.data as { plans: BillingPlan[]; currency: string })

export const fetchBillingMe = () => api.get('/billing/me').then((r) => r.data as {
  plan: 'discover' | 'edge' | 'intelligence'
  billing_period: string
  status: string
  expires_at: string | null
  provider_subscription_id?: string | null
})

export const cancelBillingSubscription = () => api.post('/billing/cancel').then((r) => r.data as {
  cancelled: boolean
  access_until: string
})

export interface CheckoutSession {
  checkout_type: 'order' | 'subscription'
  key_id: string
  order_id?: string
  subscription_id?: string
  amount?: number
  currency?: string
  plan: 'edge' | 'intelligence'
  billing_period: 'monthly' | 'annual' | 'one_time'
}

export const createBillingCheckout = (plan: CheckoutSession['plan'], billing_period: CheckoutSession['billing_period']) =>
  api.post('/billing/checkout', { plan, billing_period }).then((r) => r.data as CheckoutSession)

export const verifyBillingPayment = (payload: {
  payment_id: string
  signature: string
  order_id?: string
  subscription_id?: string
}) => api.post('/billing/verify', payload).then((r) => r.data)

export const postLogout = () =>
  api.post('/auth/logout').then((r) => r.data)

export const postAuthLogout = postLogout

export const postAuthHeartbeat = () => api.post('/auth/heartbeat').then((r) => r.data)

export const postAnalyticsEvent = (event: {
  event_type: 'view' | 'action'
  view: string
  dashboard?: string
  symbol?: string
}) => api.post('/auth/events', event).then((r) => r.data)

export const fetchUserAnalytics = (days: number) =>
  api.get('/auth/analytics', { params: { days } }).then((r) => r.data as {
    period_days: number
    summary: {
      users: number
      sessions: number
      average_session_seconds: number
      consented_sessions: number
    }
    users: Array<{ email: string; display_name: string; role: string; last_login_at: string }>
    sessions: Array<{ session_id: string; email: string; started_at: string; last_seen_at: string; ended_at: string | null; ip_prefix: string | null; analytics_consent: boolean }>
    top_views: Array<{ view: string; dashboard: string | null; events: number }>
  })

export const fetchSymbolList = () =>
  api.get('/stocks/symbols').then((r) => r.data as string[])

export interface StockSymbolOption {
  symbol: string
  display_symbol: string
  company_name: string
  exchange: 'NSE' | 'BSE'
}

export const fetchSymbolDirectory = () =>
  api.get('/stocks/symbols', { params: { include_labels: true } }).then((r) => r.data as StockSymbolOption[])

export type NewsCategory = 'actions' | 'results' | 'announcements'

export interface NseEvent {
  id: string
  category: NewsCategory
  title: string
  description: string
  link: string | null
  published_at: string | null
  event_date: string | null
  event_date_label: string | null
  event_timezone: string | null
  source: string
}

export interface NseEventsResponse {
  events: NseEvent[]
  total: number
  source: string
  source_url: string
  fetched_at: string
  stale: boolean
}

export const fetchNseEvents = (category: NewsCategory, search = '') =>
  api.get('/events', { params: { category, search: search || undefined, limit: 100 } })
    .then((r) => r.data as NseEventsResponse)

// ── WebSocket chat (streaming) ────────────────────────────────────────────
export function createChatSocket(
  onMessage: (chunk: string) => void,
  onDone: (data: unknown) => void,
  onError: () => void,
): WebSocket {
  const socketUrl = new URL('/ws/chat', api.defaults.baseURL?.startsWith('http')
    ? api.defaults.baseURL
    : location.origin)
  socketUrl.protocol = socketUrl.protocol === 'https:' ? 'wss:' : 'ws:'
  const ws = new WebSocket(socketUrl)
  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data)
    if (msg.type === 'chunk') onMessage(msg.content)
    else if (msg.type === 'done') onDone(msg.data)
    else if (msg.type === 'error') onError()
  }
  return ws
}
