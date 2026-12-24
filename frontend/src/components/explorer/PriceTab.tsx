import { useEffect, useRef, useState } from 'react'
import { useQueries, useQuery } from '@tanstack/react-query'
import { createChart, ColorType, CrosshairMode } from 'lightweight-charts'
import { Download, Pause, Play, Plus, X } from 'lucide-react'
import clsx from 'clsx'
import { fetchOHLCV, fetchSymbolList } from '@/services/api'

type Timeframe = '1D' | '1W' | '1M'
type ChartRange = '3M' | '6M' | '1Y' | '3Y' | 'All'
type Indicator = 'SMA 20' | 'SMA 50' | 'SMA 200' | 'Bollinger' | 'RSI 14'

interface Candle {
  time: `${number}-${number}-${number}`
  open: number
  high: number
  low: number
  close: number
  volume: number
}

const GRID_SIZES = [1, 4, 9, 16]
const INDICATORS: Indicator[] = ['SMA 20', 'SMA 50', 'SMA 200', 'Bollinger', 'RSI 14']

export default function PriceTab({ symbol }: { symbol: string }) {
  const [chartSymbols, setChartSymbols] = useState([symbol])
  const [symbolToAdd, setSymbolToAdd] = useState('')
  const [gridSize, setGridSize] = useState(1)
  const [timeframe, setTimeframe] = useState<Timeframe>('1D')
  const [range, setRange] = useState<ChartRange>('1Y')
  const [indicators, setIndicators] = useState<Indicator[]>(['SMA 20', 'SMA 50'])
  const [levels, setLevels] = useState<Record<string, number[]>>({})
  const [replayPercent, setReplayPercent] = useState(100)
  const [isPlaying, setIsPlaying] = useState(false)
  const chartRefs = useRef<Record<string, Candle[]>>({})

  const { data: availableSymbols = [] } = useQuery({
    queryKey: ['symbols'],
    queryFn: fetchSymbolList,
    staleTime: 60 * 60 * 1000,
  })

  useEffect(() => {
    setChartSymbols([symbol])
    setLevels({})
    setReplayPercent(100)
  }, [symbol])

  const visibleSymbols = chartSymbols.slice(0, gridSize)
  const queries = useQueries({
    queries: visibleSymbols.map((chartSymbol) => ({
      queryKey: ['ohlcv', chartSymbol],
      queryFn: () => fetchOHLCV(chartSymbol),
      staleTime: 5 * 60 * 1000,
    })),
  })
  const datasets = visibleSymbols.map((chartSymbol, index) => ({
    symbol: chartSymbol,
    rows: (queries[index]?.data ?? []) as Record<string, unknown>[],
    loading: queries[index]?.isLoading ?? false,
    error: queries[index]?.isError ?? false,
  }))

  const addSymbol = () => {
    if (!symbolToAdd || chartSymbols.includes(symbolToAdd) || chartSymbols.length >= 16) return
    setChartSymbols((current) => [...current, symbolToAdd])
    setSymbolToAdd('')
  }

  const toggleIndicator = (indicator: Indicator) => {
    setIndicators((current) => current.includes(indicator)
      ? current.filter((value) => value !== indicator)
      : [...current, indicator])
  }

  const addCloseLevel = (chartSymbol: string) => {
    const candles = chartRefs.current[chartSymbol]
    const close = candles?.[candles.length - 1]?.close
    if (close === undefined) return
    setLevels((current) => ({ ...current, [chartSymbol]: [...(current[chartSymbol] ?? []), close] }))
  }

  const exportCsv = () => {
    const rows = datasets.flatMap(({ symbol: chartSymbol, rows }) =>
      prepareCandles(rows, timeframe, range).map((candle) => ({ symbol: chartSymbol, ...candle })))
    if (!rows.length) return
    const columns = ['symbol', 'time', 'open', 'high', 'low', 'close', 'volume'] as const
    const csv = [columns.join(','), ...rows.map((row) => columns.map((key) => row[key]).join(','))].join('\n')
    const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
    const link = document.createElement('a')
    link.href = url
    link.download = `marketlens-${timeframe.toLowerCase()}-${new Date().toISOString().slice(0, 10)}.csv`
    link.click()
    URL.revokeObjectURL(url)
  }

  useEffect(() => {
    if (!isPlaying) return
    const timer = window.setInterval(() => {
      setReplayPercent((current) => Math.min(100, current + 1))
    }, 500)
    return () => window.clearInterval(timer)
  }, [isPlaying])

  useEffect(() => {
    if (replayPercent >= 100) setIsPlaying(false)
  }, [replayPercent])

  const availableToAdd = availableSymbols.filter((candidate) => !chartSymbols.includes(candidate))

  return (
    <div className="space-y-4 animate-fade-in">
      <div className="glass rounded-lg p-3 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1" role="group" aria-label="Chart layout">
            {GRID_SIZES.map((size) => (
              <button key={size} onClick={() => setGridSize(size)} title={`${size} chart${size > 1 ? 's' : ''}`}
                className={clsx('h-8 min-w-8 px-2 text-xs rounded transition-colors', gridSize === size ? 'bg-accent text-white' : 'text-text-muted hover:bg-surface-hover hover:text-text-primary')}>
                {size}
              </button>
            ))}
          </div>

          <select aria-label="Add symbol" value={symbolToAdd} onChange={(event) => setSymbolToAdd(event.target.value)}
            className="h-8 max-w-48 rounded border border-border bg-bg-100 px-2 text-xs text-text-primary">
            <option value="">Add symbol…</option>
            {availableToAdd.map((candidate) => <option key={candidate} value={candidate}>{candidate}</option>)}
          </select>
          <button onClick={addSymbol} disabled={!symbolToAdd || chartSymbols.length >= 16} title="Add chart"
            className="btn-ghost h-8 px-2 disabled:opacity-40"><Plus size={14} /></button>

          <span className="mx-1 h-5 w-px bg-border" />
          <SegmentControl label="Interval" value={timeframe} values={['1D', '1W', '1M']} onChange={(value) => setTimeframe(value as Timeframe)} />
          <SegmentControl label="Range" value={range} values={['3M', '6M', '1Y', '3Y', 'All']} onChange={(value) => setRange(value as ChartRange)} />
          <button onClick={exportCsv} title="Export chart data as CSV" className="btn-ghost ml-auto h-8 px-2"><Download size={14} /></button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[11px] text-text-muted">Studies</span>
          {INDICATORS.map((indicator) => (
            <button key={indicator} onClick={() => toggleIndicator(indicator)}
              aria-pressed={indicators.includes(indicator)}
              className={clsx('rounded border px-2 py-1 text-[11px] transition-colors', indicators.includes(indicator) ? 'border-accent/40 bg-accent-dim text-accent' : 'border-border text-text-muted hover:text-text-primary')}>
              {indicator}
            </button>
          ))}
          <span className="ml-auto text-[11px] text-text-muted">NSE EOD · latest {datasets.flatMap((item) => item.rows).at(-1)?.Date?.toString() ?? '—'}</span>
        </div>

        <div className="flex items-center gap-2 border-t border-border pt-3">
          <button onClick={() => {
            setReplayPercent((current) => current >= 100 ? 35 : 100)
            setIsPlaying(false)
          }} className="btn-ghost h-8 px-2 text-xs" title="Start or reset bar replay">
            Replay
          </button>
          <button onClick={() => setIsPlaying((current) => !current)} disabled={replayPercent >= 100}
            title={isPlaying ? 'Pause replay' : 'Play replay'} className="btn-ghost h-8 px-2 disabled:opacity-40">
            {isPlaying ? <Pause size={14} /> : <Play size={14} />}
          </button>
          <input aria-label="Replay position" type="range" min="10" max="100" step="1" value={replayPercent}
            onChange={(event) => { setReplayPercent(Number(event.target.value)); setIsPlaying(false) }}
            className="min-w-24 flex-1 accent-accent" />
          <span className="w-10 text-right font-mono text-[11px] text-text-muted">{replayPercent}%</span>
        </div>
      </div>

      <div className={clsx('grid grid-cols-1 gap-3 md:grid-cols-2', gridSize >= 9 && '2xl:grid-cols-4')}>
        {Array.from({ length: gridSize }, (_, index) => {
          const item = datasets[index]
          if (!item) return <div key={`empty-${index}`} className="min-h-[280px] rounded-lg border border-dashed border-border bg-bg-100/40" />
          if (item.loading) return <div key={item.symbol} className="min-h-[280px] rounded-lg border border-border bg-bg-100 animate-pulse" />
          if (item.error) return <div key={item.symbol} className="flex min-h-[280px] items-center justify-center rounded-lg border border-border text-xs text-text-muted">Unable to load {item.symbol}</div>

          const candles = prepareCandles(item.rows, timeframe, range)
          const visibleCount = Math.max(1, Math.floor(candles.length * replayPercent / 100))
          const replayCandles = candles.slice(0, visibleCount)
          chartRefs.current[item.symbol] = candles

          return (
            <ChartPanel key={item.symbol} symbol={item.symbol} candles={replayCandles}
              indicators={indicators} levels={levels[item.symbol] ?? []}
              onAddLevel={() => addCloseLevel(item.symbol)}
              onRemove={() => setChartSymbols((current) => current.filter((value) => value !== item.symbol))}
              removable={item.symbol !== symbol} />
          )
        })}
      </div>
    </div>
  )
}

function SegmentControl({ label, value, values, onChange }: { label: string; value: string; values: string[]; onChange: (value: string) => void }) {
  return (
    <div className="flex items-center gap-1" role="group" aria-label={label}>
      {values.map((option) => (
        <button key={option} onClick={() => onChange(option)} aria-pressed={value === option}
          className={clsx('rounded px-2 py-1 text-[11px] transition-colors', value === option ? 'bg-surface-hover text-text-primary' : 'text-text-muted hover:text-text-primary')}>
          {option}
        </button>
      ))}
    </div>
  )
}

function ChartPanel({ symbol, candles, indicators, levels, onAddLevel, onRemove, removable }: {
  symbol: string
  candles: Candle[]
  indicators: Indicator[]
  levels: number[]
  onAddLevel: () => void
  onRemove: () => void
  removable: boolean
}) {
  const priceRef = useRef<HTMLDivElement>(null)
  const rsiRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!priceRef.current || !candles.length) return
    const chart = createChart(priceRef.current, {
      layout: { background: { type: ColorType.Solid, color: 'transparent' }, textColor: '#8b96a7' },
      grid: { vertLines: { color: 'rgba(255,255,255,0.04)' }, horzLines: { color: 'rgba(255,255,255,0.04)' } },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderColor: 'rgba(255,255,255,0.07)' },
      timeScale: { borderColor: 'rgba(255,255,255,0.07)', timeVisible: true },
      width: priceRef.current.clientWidth,
      height: 245,
    })
    const main = chart.addCandlestickSeries({
      upColor: '#00d97e', downColor: '#ff4560', borderUpColor: '#00d97e',
      borderDownColor: '#ff4560', wickUpColor: '#00d97e', wickDownColor: '#ff4560',
    })
    main.setData(candles.map(({ time, open, high, low, close }) => ({ time, open, high, low, close })))

    const volume = chart.addHistogramSeries({ priceFormat: { type: 'volume' }, priceScaleId: 'volume' })
    volume.setData(candles.map((candle) => ({
      time: candle.time,
      value: candle.volume,
      color: candle.close >= candle.open ? 'rgba(0,217,126,0.35)' : 'rgba(255,69,96,0.35)',
    })))
    chart.priceScale('volume').applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } })

    for (const indicator of indicators) {
      if (indicator.startsWith('SMA')) {
        const period = Number(indicator.split(' ')[1])
        const line = chart.addLineSeries({ color: period === 20 ? '#fbbf24' : period === 50 ? '#1e90ff' : '#f97316', lineWidth: 1, crosshairMarkerVisible: false })
        line.setData(movingAverage(candles, period))
      }
      if (indicator === 'Bollinger') {
        const band = bollingerBands(candles, 20)
        for (const [values, color] of [[band.upper, 'rgba(30,144,255,0.7)'], [band.lower, 'rgba(30,144,255,0.7)']] as const) {
          const line = chart.addLineSeries({ color, lineWidth: 1, lineStyle: 2, crosshairMarkerVisible: false })
          line.setData(values)
        }
      }
    }
    levels.forEach((price) => main.createPriceLine({ price, color: '#fbbf24', lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: 'Level' }))
    chart.timeScale().fitContent()

    const resize = () => {
      if (priceRef.current) chart.resize(priceRef.current.clientWidth, 245)
    }
    const observer = new ResizeObserver(resize)
    observer.observe(priceRef.current)

    let rsiChart: ReturnType<typeof createChart> | undefined
    let rsiObserver: ResizeObserver | undefined
    if (indicators.includes('RSI 14') && rsiRef.current && candles.length > 14) {
      rsiChart = createChart(rsiRef.current, {
        layout: { background: { type: ColorType.Solid, color: 'transparent' }, textColor: '#8b96a7' },
        grid: { vertLines: { visible: false }, horzLines: { color: 'rgba(255,255,255,0.04)' } },
        rightPriceScale: { borderColor: 'rgba(255,255,255,0.07)' },
        timeScale: { visible: false }, width: rsiRef.current.clientWidth, height: 82,
      })
      const rsi = rsiChart.addLineSeries({ color: '#c084fc', lineWidth: 1, crosshairMarkerVisible: false, priceScaleId: 'right' })
      rsi.setData(relativeStrengthIndex(candles, 14))
      rsi.createPriceLine({ price: 70, color: 'rgba(255,69,96,0.5)', lineWidth: 1, lineStyle: 2, axisLabelVisible: false })
      rsi.createPriceLine({ price: 30, color: 'rgba(0,217,126,0.5)', lineWidth: 1, lineStyle: 2, axisLabelVisible: false })
      rsiChart.timeScale().fitContent()
      rsiObserver = new ResizeObserver(() => {
        if (rsiRef.current && rsiChart) rsiChart.resize(rsiRef.current.clientWidth, 82)
      })
      rsiObserver.observe(rsiRef.current)
    }

    return () => {
      observer.disconnect()
      rsiObserver?.disconnect()
      rsiChart?.remove()
      chart.remove()
    }
  }, [candles, indicators, levels])

  const last = candles[candles.length - 1]
  return (
    <section className="overflow-hidden rounded-lg border border-border bg-bg-100/70">
      <header className="flex h-9 items-center gap-2 border-b border-border px-3">
        <span className="text-xs font-semibold text-text-primary">{symbol}</span>
        <span className="font-mono text-[11px] text-text-secondary">{last ? `₹${last.close.toFixed(2)}` : '—'}</span>
        <button onClick={onAddLevel} title="Draw a horizontal line at the latest close" className="btn-ghost ml-auto h-7 px-2 text-[10px]">+ Level</button>
        {removable && <button onClick={onRemove} title={`Remove ${symbol}`} className="btn-ghost h-7 px-1.5"><X size={12} /></button>}
      </header>
      <div ref={priceRef} className="w-full" />
      {indicators.includes('RSI 14') && <div ref={rsiRef} className="w-full border-t border-border/50" />}
      <footer className="flex items-center justify-between border-t border-border px-3 py-1.5 text-[10px] text-text-muted">
        <span>{candles.length.toLocaleString()} bars · {candles.at(-1)?.time ?? '—'}</span>
        <span>{indicators.includes('RSI 14') ? 'RSI 14' : 'Volume'}</span>
      </footer>
    </section>
  )
}

function prepareCandles(rows: Record<string, unknown>[], timeframe: Timeframe, range: ChartRange): Candle[] {
  const source = rows.map((row) => ({
    time: new Date(String(row.Date)).toISOString().slice(0, 10) as Candle['time'],
    open: Number(row.Open), high: Number(row.High), low: Number(row.Low),
    close: Number(row.Close), volume: Number(row.Volume),
  })).filter((row) => Number.isFinite(row.close)).sort((a, b) => a.time.localeCompare(b.time))
  const grouped = timeframe === '1D' ? source : source.reduce<Candle[]>((result, candle) => {
    const date = new Date(`${candle.time}T00:00:00Z`)
    if (timeframe === '1W') date.setUTCDate(date.getUTCDate() - ((date.getUTCDay() + 6) % 7))
    else date.setUTCDate(1)
    const key = date.toISOString().slice(0, 10) as Candle['time']
    const previous = result[result.length - 1]
    if (previous?.time === key) {
      previous.high = Math.max(previous.high, candle.high)
      previous.low = Math.min(previous.low, candle.low)
      previous.close = candle.close
      previous.volume += candle.volume
    } else result.push({ ...candle, time: key })
    return result
  }, [])
  if (range === 'All' || !grouped.length) return grouped

  const days = range === '3M' ? 92 : range === '6M' ? 183 : range === '1Y' ? 365 : 1095
  const cutoff = new Date(`${grouped[grouped.length - 1].time}T00:00:00Z`)
  cutoff.setUTCDate(cutoff.getUTCDate() - days)
  return grouped.filter((candle) => new Date(`${candle.time}T00:00:00Z`) >= cutoff)
}

function movingAverage(candles: Candle[], period: number) {
  return candles.slice(period - 1).map((candle, index) => ({
    time: candle.time,
    value: candles.slice(index, index + period).reduce((sum, item) => sum + item.close, 0) / period,
  }))
}

function bollingerBands(candles: Candle[], period: number) {
  const upper: { time: Candle['time']; value: number }[] = []
  const lower: { time: Candle['time']; value: number }[] = []
  for (let index = period - 1; index < candles.length; index += 1) {
    const values = candles.slice(index - period + 1, index + 1).map((item) => item.close)
    const mean = values.reduce((sum, value) => sum + value, 0) / period
    const deviation = Math.sqrt(values.reduce((sum, value) => sum + (value - mean) ** 2, 0) / period)
    upper.push({ time: candles[index].time, value: mean + 2 * deviation })
    lower.push({ time: candles[index].time, value: mean - 2 * deviation })
  }
  return { upper, lower }
}

function relativeStrengthIndex(candles: Candle[], period: number) {
  const result: { time: Candle['time']; value: number }[] = []
  for (let index = period; index < candles.length; index += 1) {
    let gains = 0
    let losses = 0
    for (let offset = index - period + 1; offset <= index; offset += 1) {
      const change = candles[offset].close - candles[offset - 1].close
      if (change > 0) gains += change
      else losses -= change
    }
    const relative = losses === 0 ? 100 : (gains / period) / (losses / period)
    result.push({ time: candles[index].time, value: 100 - 100 / (1 + relative) })
  }
  return result
}