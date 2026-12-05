import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { Briefcase, Search, ShieldCheck, Users } from 'lucide-react'
import { apmsApi, formatCurrency } from '../services/apiClient'
import type { ClientSummary, DashboardSummary, SnapshotPoint } from '../types/api'

const DONUT_COLORS = ['#FACC15', '#E5E7EB', '#FEF9C3', '#FDE68A']

export function OverviewPage() {
  const navigate = useNavigate()
  const [summary, setSummary] = useState<DashboardSummary | null>(null)
  const [clients, setClients] = useState<ClientSummary[]>([])
  const [perfPoints, setPerfPoints] = useState<SnapshotPoint[]>([])
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)

  const load = async () => {
    try {
      const [s, c] = await Promise.all([apmsApi.getDashboardSummary(), apmsApi.getClients()])
      setSummary(s)
      setClients(c)
      if (c.length > 0) {
        const perf = await apmsApi.getClientPerformance(c[0].id)
        setPerfPoints(perf.snapshots)
      }
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
    const timer = setInterval(load, 4000)
    return () => clearInterval(timer)
  }, [])

  const filteredClients = useMemo(() => {
    const q = search.trim().toLowerCase()
    if (!q) return clients
    return clients.filter(
      (c) => c.external_code.toLowerCase().includes(q) || c.name.toLowerCase().includes(q)
    )
  }, [clients, search])

  // Donut: AUM distribution by risk tier + cash reserve from live accounts
  const donutData = useMemo(() => {
    const tiers: Record<string, number> = { MODERATE: 0, CONSERVATIVE: 0, AGGRESSIVE: 0 }
    let totalCash = 0
    for (const c of filteredClients) {
      const cash = Number(c.cash_balance) || 0
      const invested = Math.max(0, (Number(c.portfolio_value) || 0) - cash)
      totalCash += cash
      tiers[c.risk_tolerance] = (tiers[c.risk_tolerance] || 0) + invested
    }
    const items = [
      { name: 'Aggressive', value: Math.round(tiers.AGGRESSIVE) },
      { name: 'Moderate', value: Math.round(tiers.MODERATE) },
      { name: 'Conservative', value: Math.round(tiers.CONSERVATIVE) },
      { name: 'Cash Reserve', value: Math.round(totalCash) },
    ]
    const total = items.reduce((acc, x) => acc + x.value, 0) || 1
    return items.map((x) => ({ ...x, pct: Math.round((x.value / total) * 100) }))
  }, [filteredClients])

  // Dual smooth curve chart from real snapshots (Portfolio NAV vs Initial Baseline)
  const trajectoryData = useMemo(() => {
    if (perfPoints.length === 0) return []
    const step = Math.max(1, Math.floor(perfPoints.length / 24))
    return perfPoints
      .filter((_, i) => i % step === 0 || i === perfPoints.length - 1)
      .map((p) => ({
        date: p.snapshot_date.slice(0, 7),
        nav: Number(p.total_value),
        invested: Number(p.invested_value),
      }))
  }, [perfPoints])

  // Sparkline data for Executed Trades / Recent client returns
  const sparkData = useMemo(
    () =>
      filteredClients.slice(0, 10).map((c) => ({
        label: c.external_code.replace('CL-', ''),
        val: Number(c.portfolio_value),
      })),
    [filteredClients]
  )

  // Alternating black/yellow bars for the 7 agents
  const agentBarData = useMemo(() => {
    const list = summary?.agent_statuses ?? []
    if (list.length === 0) {
      return [
        { short: 'P', ms: 0 },
        { short: 'M', ms: 0 },
        { short: 'S', ms: 0 },
        { short: 'R', ms: 0 },
        { short: 'C', ms: 0 },
        { short: 'E', ms: 0 },
        { short: 'Rep', ms: 0 },
      ]
    }
    return list.map((a) => ({
      short: a.agent_name.replace('Agent', '').slice(0, 4),
      full: a.agent_name,
      ms: Number(Math.max(0.2, a.avg_duration_ms).toFixed(2)),
    }))
  }, [summary])

  const formatCompactAum = (val: string | number) => {
    const n = Number(val)
    if (!Number.isFinite(n)) return '$0'
    if (n >= 1_000_000) return `$${(n / 1_000_000).toFixed(2)}M`
    return formatCurrency(n)
  }

  return (
    <div className="space-y-6">
      {/* Header Row matching reference: Title left, Search right */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-neutral-950">Dashboard</h1>
          <p className="text-xs text-neutral-500">
            Day {summary?.current_day_index ?? 0} / {summary?.total_days ?? 504} · Status:{' '}
            <span className="font-semibold text-neutral-800">{summary?.simulation_status ?? 'IDLE'}</span>
            {summary?.current_date ? ` (${summary.current_date})` : ''}
          </p>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault()
            navigate('/clients')
          }}
          className="relative w-full sm:w-72"
        >
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search..."
            className="w-full rounded-xl border border-neutral-200 bg-white py-2 pl-4 pr-10 text-sm text-neutral-800 placeholder-neutral-400 shadow-sm focus:border-[#FACC15] focus:outline-none"
          />
          <Search className="pointer-events-none absolute right-3 top-2.5 h-4 w-4 text-neutral-400" />
        </form>
      </div>

      {loading && !summary ? (
        <div className="rounded-2xl border border-neutral-200 bg-white p-8 text-sm text-neutral-500">
          Loading portfolio metrics...
        </div>
      ) : (
        <>
          {/* Row 1: Summary Donut (5 cols) + Dual Area Chart (7 cols) */}
          <div className="grid gap-6 lg:grid-cols-12">
            <div className="rounded-2xl border border-neutral-200/90 bg-white p-6 shadow-[0_1px_3px_rgba(0,0,0,0.03)] lg:col-span-5">
              <div className="mb-2 flex items-center justify-between">
                <h2 className="text-base font-bold text-neutral-900">Summary</h2>
                <span className="text-xs text-neutral-400">AUM Split</span>
              </div>
              <div className="grid items-center gap-4 sm:grid-cols-2">
                <div className="space-y-3.5">
                  {donutData.map((d, idx) => (
                    <div key={d.name} className="flex items-center justify-between text-xs">
                      <div className="flex items-center gap-2.5">
                        <span
                          className="h-3 w-3 rounded-full"
                          style={{ backgroundColor: DONUT_COLORS[idx % DONUT_COLORS.length] }}
                        />
                        <span className="font-medium text-neutral-600">{d.name}</span>
                      </div>
                      <span className="font-semibold text-neutral-900">{d.pct}%</span>
                    </div>
                  ))}
                </div>

                <div className="h-52">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={donutData}
                        dataKey="value"
                        nameKey="name"
                        innerRadius={44}
                        outerRadius={84}
                        paddingAngle={1}
                        stroke="none"
                      >
                        {donutData.map((_, idx) => (
                          <Cell key={idx} fill={DONUT_COLORS[idx % DONUT_COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip
                        formatter={(value: number) => formatCurrency(value)}
                        contentStyle={{
                          backgroundColor: '#FFFFFF',
                          borderColor: '#E5E7EB',
                          borderRadius: '12px',
                          fontSize: '12px',
                        }}
                      />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>

            <div className="rounded-2xl border border-neutral-200/90 bg-white p-6 shadow-[0_1px_3px_rgba(0,0,0,0.03)] lg:col-span-7">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-3">
                  <h2 className="text-base font-bold text-neutral-900">Portfolio Performance</h2>
                  <span className="rounded-lg bg-[#FDE047] px-2.5 py-1 text-xs font-bold text-neutral-950 shadow-sm">
                    {formatCurrency(summary?.total_aum ?? 0)}
                  </span>
                </div>
                <span className="text-xs font-medium text-neutral-500">
                  {summary?.total_days ?? 504} Trading Days
                </span>
              </div>

              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={trajectoryData}>
                    <defs>
                      <linearGradient id="yellowGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#FACC15" stopOpacity={0.35} />
                        <stop offset="95%" stopColor="#FACC15" stopOpacity={0.02} />
                      </linearGradient>
                      <linearGradient id="grayGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#D1D5DB" stopOpacity={0.35} />
                        <stop offset="95%" stopColor="#D1D5DB" stopOpacity={0.02} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#F3F4F6" vertical={false} />
                    <XAxis dataKey="date" tick={{ fill: '#9CA3AF', fontSize: 11 }} axisLine={false} tickLine={false} />
                    <YAxis
                      tick={{ fill: '#9CA3AF', fontSize: 11 }}
                      axisLine={false}
                      tickLine={false}
                      domain={['auto', 'auto']}
                      tickFormatter={(v) => `$${Math.round(v / 1000)}k`}
                    />
                    <Tooltip
                      formatter={(value: number) => formatCurrency(value)}
                      contentStyle={{
                        backgroundColor: '#FFFFFF',
                        borderColor: '#E5E7EB',
                        borderRadius: '12px',
                        fontSize: '12px',
                      }}
                    />
                    <Area
                      type="monotone"
                      dataKey="invested"
                      name="Invested Capital"
                      stroke="#D1D5DB"
                      strokeWidth={2}
                      fill="url(#grayGrad)"
                    />
                    <Area
                      type="monotone"
                      dataKey="nav"
                      name="Total NAV (Sample)"
                      stroke="#FACC15"
                      strokeWidth={2.5}
                      fill="url(#yellowGrad)"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          {/* Row 2: Executed Trades (4 cols) + Agent Latency Bars (4 cols) + 3 Stacked Metric Cards (4 cols) */}
          <div className="grid gap-6 lg:grid-cols-12">
            {/* Bottom Left */}
            <div className="rounded-2xl border border-neutral-200/90 bg-white p-6 shadow-[0_1px_3px_rgba(0,0,0,0.03)] lg:col-span-4">
              <div className="flex items-start justify-between">
                <div>
                  <h3 className="text-sm font-bold text-neutral-900">Executed Trades</h3>
                  <p className="text-xs text-neutral-400">
                    Proposed: {summary?.total_proposed_orders ?? 0}
                  </p>
                </div>
              </div>

              <div className="mt-4 flex items-center justify-between gap-4">
                <Link
                  to="/reports"
                  className="rounded-xl bg-neutral-950 px-5 py-2.5 text-xs font-semibold text-white transition hover:bg-neutral-800"
                >
                  See more
                </Link>
                <div className="text-2xl font-bold tracking-tight text-neutral-900">
                  {summary?.total_executed_trades ?? 0}
                </div>
              </div>

              <div className="mt-5 h-28">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={sparkData}>
                    <XAxis dataKey="label" tick={{ fill: '#9CA3AF', fontSize: 10 }} axisLine={false} tickLine={false} />
                    <Tooltip
                      formatter={(v: number) => formatCurrency(v)}
                      contentStyle={{
                        backgroundColor: '#FFFFFF',
                        borderColor: '#E5E7EB',
                        borderRadius: '10px',
                        fontSize: '11px',
                      }}
                    />
                    <Area
                      type="monotone"
                      dataKey="val"
                      name="Client NAV"
                      stroke="#FACC15"
                      strokeWidth={2.5}
                      fill="#FEF9C3"
                      fillOpacity={0.35}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* Bottom Center */}
            <div className="rounded-2xl border border-neutral-200/90 bg-white p-6 shadow-[0_1px_3px_rgba(0,0,0,0.03)] lg:col-span-4">
              <div className="flex items-start justify-between">
                <div>
                  <h3 className="text-sm font-bold text-neutral-900">Agent Latency</h3>
                  <p className="text-xs text-neutral-400">7-agent LangGraph pipeline</p>
                </div>
              </div>

              <div className="mt-4 flex items-center justify-between gap-4">
                <Link
                  to="/agents"
                  className="rounded-xl bg-[#FDE047] px-5 py-2.5 text-xs font-bold text-neutral-950 transition hover:bg-[#FACC15]"
                >
                  View agents
                </Link>
                <div className="text-2xl font-bold tracking-tight text-neutral-900">
                  {summary?.compliance_violations_executed ?? 0} Breaches
                </div>
              </div>

              <div className="mt-5 h-28">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={agentBarData}>
                    <XAxis dataKey="short" tick={{ fill: '#9CA3AF', fontSize: 10 }} axisLine={false} tickLine={false} />
                    <Tooltip
                      formatter={(v: number) => `${v} ms`}
                      contentStyle={{
                        backgroundColor: '#FFFFFF',
                        borderColor: '#E5E7EB',
                        borderRadius: '10px',
                        fontSize: '11px',
                      }}
                    />
                    <Bar dataKey="ms" radius={[8, 8, 8, 8]}>
                      {agentBarData.map((_, idx) => (
                        <Cell key={idx} fill={idx % 2 === 0 ? '#FACC15' : '#111827'} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            {/* Bottom Right Stack: 3 crisp white tiles with yellow line icons */}
            <div className="flex flex-col justify-between gap-4 lg:col-span-4">
              <div className="flex items-center justify-between rounded-2xl border border-neutral-200/90 bg-white px-6 py-4 shadow-[0_1px_3px_rgba(0,0,0,0.03)]">
                <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-[#FEF9C3] text-neutral-900">
                  <Briefcase className="h-5 w-5 text-[#CA8A04]" />
                </div>
                <div className="text-right">
                  <div className="text-2xl font-bold tracking-tight text-neutral-950">
                    {formatCompactAum(summary?.total_aum ?? 0)}
                  </div>
                  <div className="text-xs text-neutral-400">
                    Total AUM (Init: {formatCompactAum(summary?.initial_aum ?? 0)})
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-between rounded-2xl border border-neutral-200/90 bg-white px-6 py-4 shadow-[0_1px_3px_rgba(0,0,0,0.03)]">
                <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-[#FEF9C3] text-neutral-900">
                  <Users className="h-5 w-5 text-[#CA8A04]" />
                </div>
                <div className="text-right">
                  <div className="text-2xl font-bold tracking-tight text-neutral-950">
                    {summary?.managed_accounts ?? 0}
                  </div>
                  <div className="text-xs text-neutral-400">
                    Managed Accounts · Return {(summary?.overall_return_pct ?? 0).toFixed(2)}%
                  </div>
                </div>
              </div>

              <div className="flex items-center justify-between rounded-2xl border border-neutral-200/90 bg-white px-6 py-4 shadow-[0_1px_3px_rgba(0,0,0,0.03)]">
                <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-[#FEF9C3] text-neutral-900">
                  <ShieldCheck className="h-5 w-5 text-[#CA8A04]" />
                </div>
                <div className="text-right">
                  <div className="text-2xl font-bold tracking-tight text-neutral-950">
                    {summary?.rejected_trades ?? 0}
                  </div>
                  <div className="text-xs text-neutral-400">
                    Rejected Proposals · {summary?.compliance_violations_executed ?? 0} Breaches
                  </div>
                </div>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  )
}
