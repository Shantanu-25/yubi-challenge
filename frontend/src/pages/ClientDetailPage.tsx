import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { KpiCard } from '../components/KpiCard'
import { StatusBadge } from '../components/StatusBadge'
import { apmsApi, formatCurrency } from '../services/apiClient'
import type { ClientDetailResponse, ExecutedOrderResponse, SnapshotPoint } from '../types/api'

export function ClientDetailPage() {
  const { clientId } = useParams<{ clientId: string }>()
  const [detail, setDetail] = useState<ClientDetailResponse | null>(null)
  const [snapshots, setSnapshots] = useState<SnapshotPoint[]>([])
  const [trades, setTrades] = useState<ExecutedOrderResponse[]>([])

  useEffect(() => {
    if (!clientId) return
    Promise.all([
      apmsApi.getClientDetail(clientId),
      apmsApi.getClientPerformance(clientId),
      apmsApi.getExecutions(clientId, 100),
    ]).then(([d, p, t]) => {
      setDetail(d)
      setSnapshots(p.snapshots)
      setTrades(t)
    })
  }, [clientId])

  if (!detail) {
    return <div className="text-sm text-neutral-500">Loading client portfolio...</div>
  }

  const { summary, profile, holdings } = detail
  const allocCats = Array.from(
    new Set([...Object.keys(holdings.target_allocation), ...Object.keys(holdings.current_allocation)])
  )
  const allocData = allocCats.map((cat) => ({
    category: cat,
    target: Number(((holdings.target_allocation[cat] ?? 0) * 100).toFixed(2)),
    current: Number(((holdings.current_allocation[cat] ?? 0) * 100).toFixed(2)),
  }))

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <Link to="/clients" className="text-xs font-semibold text-neutral-500 hover:text-neutral-950">
            ← Back to all clients
          </Link>
          <div className="mt-1 flex items-center gap-3">
            <h1 className="text-2xl font-bold tracking-tight text-neutral-950">
              {summary.external_code} — {summary.name}
            </h1>
            <StatusBadge status={summary.risk_tolerance} />
          </div>
          <p className="text-xs text-neutral-500">
            Objective: {summary.objective_code} · Horizon: {profile.horizon_years} yrs · Liquidity:{' '}
            {profile.liquidity_need} · Restricted:{' '}
            {profile.restricted_asset_symbols.length > 0
              ? profile.restricted_asset_symbols.join(', ')
              : 'None'}
          </p>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <KpiCard title="Portfolio NAV" value={formatCurrency(holdings.total_value)} accent="amber" />
        <KpiCard
          title="Cash Balance"
          value={formatCurrency(holdings.cash_balance)}
          subtitle={`${holdings.cash_weight_pct.toFixed(2)}% of NAV`}
        />
        <KpiCard
          title="Cumulative Return"
          value={`${summary.cumulative_return_pct.toFixed(2)}%`}
          accent={summary.cumulative_return_pct >= 0 ? 'emerald' : 'rose'}
        />
        <KpiCard
          title="Sharpe / Vol"
          value={summary.sharpe_ratio !== null ? summary.sharpe_ratio.toFixed(2) : '—'}
          subtitle={`Ann. Vol: ${
            summary.volatility_annualized !== null ? `${summary.volatility_annualized.toFixed(2)}%` : '—'
          }`}
        />
        <KpiCard
          title="Max Drawdown / Drift"
          value={`${summary.max_drawdown.toFixed(2)}%`}
          subtitle={`Current drift: ${holdings.max_drift_pct.toFixed(2)}%`}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-neutral-200/90 bg-white p-6 shadow-[0_1px_3px_rgba(0,0,0,0.03)]">
          <h2 className="mb-4 text-sm font-bold text-neutral-900">Historical NAV Performance</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={snapshots}>
                <defs>
                  <linearGradient id="clientNavGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#FACC15" stopOpacity={0.35} />
                    <stop offset="95%" stopColor="#FACC15" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#F3F4F6" vertical={false} />
                <XAxis dataKey="snapshot_date" tick={{ fill: '#9CA3AF', fontSize: 10 }} minTickGap={30} />
                <YAxis tick={{ fill: '#9CA3AF', fontSize: 11 }} domain={['auto', 'auto']} />
                <Tooltip
                  formatter={(v: number) => formatCurrency(v)}
                  contentStyle={{ backgroundColor: '#FFFFFF', borderColor: '#E5E7EB', borderRadius: '12px' }}
                />
                <Area
                  type="monotone"
                  dataKey="total_value"
                  name="NAV ($)"
                  stroke="#FACC15"
                  strokeWidth={2.5}
                  fill="url(#clientNavGrad)"
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-2xl border border-neutral-200/90 bg-white p-6 shadow-[0_1px_3px_rgba(0,0,0,0.03)]">
          <h2 className="mb-4 text-sm font-bold text-neutral-900">Current vs Target Allocation (%)</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={allocData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#F3F4F6" vertical={false} />
                <XAxis dataKey="category" tick={{ fill: '#9CA3AF', fontSize: 10 }} />
                <YAxis tick={{ fill: '#9CA3AF', fontSize: 11 }} unit="%" />
                <Tooltip
                  contentStyle={{ backgroundColor: '#FFFFFF', borderColor: '#E5E7EB', borderRadius: '12px' }}
                />
                <Legend />
                <Bar dataKey="target" name="Target %" fill="#111827" radius={[6, 6, 0, 0]} />
                <Bar dataKey="current" name="Current %" fill="#FACC15" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-neutral-200/90 bg-white p-6 shadow-[0_1px_3px_rgba(0,0,0,0.03)]">
          <h2 className="mb-3 text-sm font-bold text-neutral-900">Portfolio Holdings</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-neutral-200 text-neutral-500">
                <tr>
                  <th className="py-2.5">Symbol</th>
                  <th className="py-2.5">Category</th>
                  <th className="py-2.5 text-right">Qty</th>
                  <th className="py-2.5 text-right">Price</th>
                  <th className="py-2.5 text-right">Value</th>
                  <th className="py-2.5 text-right">Weight</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-neutral-100">
                {holdings.holdings.map((h) => (
                  <tr key={h.asset_id}>
                    <td className="py-2.5 font-bold text-neutral-900">{h.symbol}</td>
                    <td className="py-2.5 text-neutral-500">{h.category}</td>
                    <td className="py-2.5 text-right font-mono">{Number(h.quantity).toFixed(2)}</td>
                    <td className="py-2.5 text-right font-mono">{formatCurrency(h.market_price)}</td>
                    <td className="py-2.5 text-right font-mono font-semibold">{formatCurrency(h.market_value)}</td>
                    <td className="py-2.5 text-right font-mono">{h.weight_pct.toFixed(2)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="rounded-2xl border border-neutral-200/90 bg-white p-6 shadow-[0_1px_3px_rgba(0,0,0,0.03)]">
          <h2 className="mb-3 text-sm font-bold text-neutral-900">Recent Executed Trades</h2>
          <div className="max-h-72 overflow-y-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-neutral-200 text-neutral-500">
                <tr>
                  <th className="py-2.5">Date</th>
                  <th className="py-2.5">Side</th>
                  <th className="py-2.5">Symbol</th>
                  <th className="py-2.5 text-right">Qty</th>
                  <th className="py-2.5 text-right">Price</th>
                  <th className="py-2.5 text-right">Policy</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-neutral-100">
                {trades.map((t) => (
                  <tr key={t.id}>
                    <td className="py-2.5 text-neutral-500">{t.trade_date}</td>
                    <td className={`py-2.5 font-bold ${t.side === 'BUY' ? 'text-emerald-600' : 'text-amber-600'}`}>
                      {t.side}
                    </td>
                    <td className="py-2.5 font-semibold text-neutral-900">{t.symbol}</td>
                    <td className="py-2.5 text-right font-mono">{Number(t.quantity).toFixed(2)}</td>
                    <td className="py-2.5 text-right font-mono">{formatCurrency(t.execution_price)}</td>
                    <td className="py-2.5 text-right text-neutral-500">v{t.policy_version}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  )
}
