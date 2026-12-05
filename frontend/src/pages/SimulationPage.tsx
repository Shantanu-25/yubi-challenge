import { useEffect, useState } from 'react'
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { StatusBadge } from '../components/StatusBadge'
import { apmsApi } from '../services/apiClient'
import type { MarketPricePoint, SimStatusResponse } from '../types/api'

export function SimulationPage() {
  const [sims, setSims] = useState<SimStatusResponse[]>([])
  const [seed, setSeed] = useState(42)
  const [days, setDays] = useState(504)
  const [clients, setClients] = useState(50)
  const [symbol, setSymbol] = useState('ETF_SP500')
  const [prices, setPrices] = useState<MarketPricePoint[]>([])
  const [busy, setBusy] = useState(false)

  const latest = sims[0] || null

  const refresh = async () => {
    const list = await apmsApi.getSimulations()
    setSims(list)
    if (list[0]) {
      const m = await apmsApi.getMarketPrices(symbol, list[0].id)
      setPrices(m)
    }
  }

  useEffect(() => {
    refresh()
    const timer = setInterval(refresh, 2500)
    return () => clearInterval(timer)
  }, [symbol])

  const handleCreateAndStart = async () => {
    setBusy(true)
    try {
      await apmsApi.createSimulation({
        name: `APMS Sim (seed=${seed})`,
        seed,
        total_days: days,
        num_clients: clients,
        auto_start: true,
      })
      await refresh()
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-neutral-950">
          Simulation Schedule & Market Replay
        </h1>
        <p className="text-xs text-neutral-500">
          Configure random seed, start/pause/resume/reset 2-year simulations, and inspect simulated market regimes
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="space-y-4 rounded-2xl border border-neutral-200/90 bg-white p-6 shadow-[0_1px_3px_rgba(0,0,0,0.03)]">
          <h2 className="text-sm font-bold text-neutral-900">New Simulation Run</h2>
          <div className="grid grid-cols-3 gap-3 text-xs">
            <label className="space-y-1">
              <span className="font-medium text-neutral-500">Seed</span>
              <input
                type="number"
                value={seed}
                onChange={(e) => setSeed(Number(e.target.value))}
                className="w-full rounded-xl border border-neutral-200 bg-neutral-50 px-2.5 py-2 font-mono text-neutral-900 focus:border-[#FACC15] focus:bg-white focus:outline-none"
              />
            </label>
            <label className="space-y-1">
              <span className="font-medium text-neutral-500">Days</span>
              <input
                type="number"
                value={days}
                onChange={(e) => setDays(Number(e.target.value))}
                className="w-full rounded-xl border border-neutral-200 bg-neutral-50 px-2.5 py-2 font-mono text-neutral-900 focus:border-[#FACC15] focus:bg-white focus:outline-none"
              />
            </label>
            <label className="space-y-1">
              <span className="font-medium text-neutral-500">Clients</span>
              <input
                type="number"
                value={clients}
                onChange={(e) => setClients(Number(e.target.value))}
                className="w-full rounded-xl border border-neutral-200 bg-neutral-50 px-2.5 py-2 font-mono text-neutral-900 focus:border-[#FACC15] focus:bg-white focus:outline-none"
              />
            </label>
          </div>
          <button
            disabled={busy}
            onClick={handleCreateAndStart}
            className="w-full rounded-xl bg-[#FDE047] px-4 py-2.5 text-sm font-bold text-neutral-950 shadow-sm transition hover:bg-[#FACC15] disabled:opacity-50"
          >
            {busy ? 'Initializing...' : 'Create & Start Simulation'}
          </button>

          {latest && (
            <div className="space-y-3 border-t border-neutral-100 pt-4">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-neutral-700">Active Run: Seed {latest.seed}</span>
                <StatusBadge status={latest.status} />
              </div>
              <div className="h-2.5 w-full overflow-hidden rounded-full bg-neutral-100">
                <div
                  className="h-full rounded-full bg-[#FACC15] transition-all"
                  style={{ width: `${latest.progress_pct}%` }}
                />
              </div>
              <div className="flex justify-between text-xs text-neutral-500">
                <span>
                  Day {latest.current_day_index} / {latest.total_days}
                </span>
                <span className="font-semibold text-neutral-800">{latest.progress_pct.toFixed(1)}%</span>
              </div>
              <div className="flex flex-wrap gap-2">
                {latest.status === 'PENDING' && (
                  <button
                    onClick={() => apmsApi.startSimulation(latest.id).then(refresh)}
                    className="rounded-xl bg-neutral-950 px-3.5 py-1.5 text-xs font-semibold text-white"
                  >
                    Start
                  </button>
                )}
                {latest.status === 'RUNNING' && (
                  <button
                    onClick={() => apmsApi.pauseSimulation(latest.id).then(refresh)}
                    className="rounded-xl bg-neutral-950 px-3.5 py-1.5 text-xs font-semibold text-white"
                  >
                    Pause
                  </button>
                )}
                {latest.status === 'PAUSED' && (
                  <button
                    onClick={() => apmsApi.resumeSimulation(latest.id).then(refresh)}
                    className="rounded-xl bg-[#FDE047] px-3.5 py-1.5 text-xs font-bold text-neutral-950"
                  >
                    Resume
                  </button>
                )}
                <button
                  onClick={() => apmsApi.resetSimulation(latest.id).then(refresh)}
                  className="rounded-xl border border-neutral-200 bg-white px-3.5 py-1.5 text-xs font-semibold text-neutral-700 hover:bg-neutral-50"
                >
                  Reset
                </button>
              </div>
            </div>
          )}
        </div>

        <div className="rounded-2xl border border-neutral-200/90 bg-white p-6 shadow-[0_1px_3px_rgba(0,0,0,0.03)] lg:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-sm font-bold text-neutral-900">Simulated Market Trajectory</h2>
            <select
              value={symbol}
              onChange={(e) => setSymbol(e.target.value)}
              className="rounded-xl border border-neutral-200 bg-neutral-50 px-3 py-1.5 text-xs font-semibold text-neutral-800 focus:border-[#FACC15] focus:outline-none"
            >
              <option value="ETF_SP500">ETF_SP500</option>
              <option value="EQ_TECH">EQ_TECH</option>
              <option value="EQ_HLTH">EQ_HLTH</option>
              <option value="GB_10Y">GB_10Y</option>
              <option value="CB_IG">CB_IG</option>
              <option value="MM_TBILL">MM_TBILL</option>
            </select>
          </div>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={prices}>
                <defs>
                  <linearGradient id="mktGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#FACC15" stopOpacity={0.35} />
                    <stop offset="95%" stopColor="#FACC15" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#F3F4F6" vertical={false} />
                <XAxis dataKey="trade_date" tick={{ fill: '#9CA3AF', fontSize: 10 }} minTickGap={40} />
                <YAxis tick={{ fill: '#9CA3AF', fontSize: 11 }} domain={['auto', 'auto']} />
                <Tooltip
                  contentStyle={{ backgroundColor: '#FFFFFF', borderColor: '#E5E7EB', borderRadius: '12px' }}
                />
                <Area
                  type="monotone"
                  dataKey="close_price"
                  name={symbol}
                  stroke="#FACC15"
                  strokeWidth={2.5}
                  fill="url(#mktGrad)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  )
}
