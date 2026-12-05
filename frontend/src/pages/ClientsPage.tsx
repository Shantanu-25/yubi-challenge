import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Search } from 'lucide-react'
import { StatusBadge } from '../components/StatusBadge'
import { apmsApi, formatCurrency } from '../services/apiClient'
import type { ClientSummary } from '../types/api'

export function ClientsPage() {
  const [clients, setClients] = useState<ClientSummary[]>([])
  const [tier, setTier] = useState<string>('')
  const [search, setSearch] = useState('')

  useEffect(() => {
    apmsApi.getClients(tier || undefined).then(setClients)
  }, [tier])

  const filtered = clients.filter(
    (c) =>
      c.external_code.toLowerCase().includes(search.toLowerCase()) ||
      c.name.toLowerCase().includes(search.toLowerCase())
  )

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-neutral-950">
            Client Balances ({filtered.length})
          </h1>
          <p className="text-xs text-neutral-500">
            Independent client mandates, risk profiles, allocations, and performance
          </p>
        </div>
        <div className="flex items-center gap-3">
          <div className="relative">
            <input
              type="text"
              placeholder="Search ID or name..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="rounded-xl border border-neutral-200 bg-white py-2 pl-3.5 pr-9 text-sm text-neutral-900 placeholder-neutral-400 shadow-sm focus:border-[#FACC15] focus:outline-none"
            />
            <Search className="pointer-events-none absolute right-3 top-2.5 h-4 w-4 text-neutral-400" />
          </div>
          <select
            value={tier}
            onChange={(e) => setTier(e.target.value)}
            className="rounded-xl border border-neutral-200 bg-white px-3.5 py-2 text-sm font-medium text-neutral-800 shadow-sm focus:border-[#FACC15] focus:outline-none"
          >
            <option value="">All Risk Tiers</option>
            <option value="CONSERVATIVE">Conservative</option>
            <option value="MODERATE">Moderate</option>
            <option value="AGGRESSIVE">Aggressive</option>
          </select>
        </div>
      </div>

      <div className="overflow-x-auto rounded-2xl border border-neutral-200/90 bg-white shadow-[0_1px_3px_rgba(0,0,0,0.03)]">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-neutral-200 bg-neutral-50/80 text-xs font-semibold uppercase tracking-wider text-neutral-500">
            <tr>
              <th className="px-4 py-3.5">Client</th>
              <th className="px-4 py-3.5">Risk Profile</th>
              <th className="px-4 py-3.5">Objective</th>
              <th className="px-4 py-3.5 text-right">Portfolio NAV</th>
              <th className="px-4 py-3.5 text-right">Return</th>
              <th className="px-4 py-3.5 text-right">Vol (Ann.)</th>
              <th className="px-4 py-3.5 text-right">Sharpe</th>
              <th className="px-4 py-3.5 text-right">Max DD</th>
              <th className="px-4 py-3.5 text-right">Drift</th>
              <th className="px-4 py-3.5">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-neutral-100">
            {filtered.map((c) => (
              <tr key={c.id} className="transition hover:bg-[#FEFCE8]/60">
                <td className="px-4 py-3">
                  <Link
                    to={`/clients/${c.id}`}
                    className="font-bold text-neutral-950 underline decoration-[#FACC15] decoration-2 underline-offset-4 hover:text-[#B45309]"
                  >
                    {c.external_code}
                  </Link>
                  <div className="text-xs text-neutral-500">{c.name}</div>
                </td>
                <td className="px-4 py-3">
                  <StatusBadge status={c.risk_tolerance} />
                </td>
                <td className="px-4 py-3 text-xs font-medium text-neutral-600">{c.objective_code}</td>
                <td className="px-4 py-3 text-right font-mono font-semibold text-neutral-900">
                  {formatCurrency(c.portfolio_value)}
                </td>
                <td
                  className={`px-4 py-3 text-right font-mono font-semibold ${
                    c.cumulative_return_pct >= 0 ? 'text-emerald-600' : 'text-rose-600'
                  }`}
                >
                  {c.cumulative_return_pct.toFixed(2)}%
                </td>
                <td className="px-4 py-3 text-right font-mono text-neutral-600">
                  {c.volatility_annualized !== null ? `${c.volatility_annualized.toFixed(2)}%` : '—'}
                </td>
                <td className="px-4 py-3 text-right font-mono text-neutral-600">
                  {c.sharpe_ratio !== null ? c.sharpe_ratio.toFixed(2) : '—'}
                </td>
                <td className="px-4 py-3 text-right font-mono text-rose-600">
                  {c.max_drawdown.toFixed(2)}%
                </td>
                <td className="px-4 py-3 text-right font-mono text-neutral-600">
                  {c.max_drift.toFixed(2)}%
                </td>
                <td className="px-4 py-3">
                  <StatusBadge status={c.status} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
