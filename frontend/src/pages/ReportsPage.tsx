import { useEffect, useState } from 'react'
import { KpiCard } from '../components/KpiCard'
import { apmsApi, formatCurrency } from '../services/apiClient'
import type { ExecutedOrderResponse, SystemReportResponse } from '../types/api'

export function ReportsPage() {
  const [report, setReport] = useState<SystemReportResponse | null>(null)
  const [executions, setExecutions] = useState<ExecutedOrderResponse[]>([])

  useEffect(() => {
    apmsApi.getSimulations().then((sims) => {
      if (sims[0]) {
        apmsApi.getSystemReport(sims[0].id).then(setReport)
        apmsApi.getExecutions(undefined, 100).then(setExecutions)
      }
    })
  }, [])

  if (!report) {
    return <div className="text-sm text-neutral-500">No simulation report available yet.</div>
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-neutral-950">Performance & Compliance Report</h1>
        <p className="text-xs text-neutral-500">
          Simulation Seed: {report.seed} · Horizon: {report.total_days} trading days · Clients:{' '}
          {report.num_clients}
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <KpiCard
          title="Final AUM"
          value={formatCurrency(report.final_aum)}
          subtitle={`Aggregate Return: ${report.aggregate_return_pct.toFixed(2)}%`}
          accent="amber"
        />
        <KpiCard
          title="Avg Sharpe / Worst MDD"
          value={report.avg_sharpe_ratio !== null ? report.avg_sharpe_ratio.toFixed(2) : '—'}
          subtitle={`Worst Max DD: ${report.worst_max_drawdown.toFixed(2)}%`}
        />
        <KpiCard
          title="Order Funnel"
          value={`${report.total_executed_orders} / ${report.total_proposed_orders}`}
          subtitle={`Approved: ${report.total_approved_orders} | Rejected: ${report.total_rejected_orders}`}
        />
        <KpiCard
          title="Compliance Breaches"
          value={report.compliance_breaches_executed}
          subtitle={`Total Tx Costs: ${formatCurrency(report.total_transaction_costs)}`}
          accent={report.compliance_breaches_executed === 0 ? 'emerald' : 'rose'}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-neutral-200/90 bg-white p-6 shadow-[0_1px_3px_rgba(0,0,0,0.03)]">
          <h2 className="mb-3 text-sm font-bold text-neutral-900">Performance by Risk Tier</h2>
          <table className="w-full text-left text-xs">
            <thead className="border-b border-neutral-200 text-neutral-500">
              <tr>
                <th className="py-2.5">Risk Tier</th>
                <th className="py-2.5 text-right">Accounts</th>
                <th className="py-2.5 text-right">Avg Return %</th>
                <th className="py-2.5 text-right">Avg Max DD %</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-100">
              {Object.entries(report.risk_tier_summary).map(([tier, stat]) => (
                <tr key={tier}>
                  <td className="py-2.5 font-bold text-neutral-900">{tier}</td>
                  <td className="py-2.5 text-right">{stat.accounts}</td>
                  <td className="py-2.5 text-right font-mono font-semibold text-emerald-600">
                    {stat.avg_return_pct.toFixed(2)}%
                  </td>
                  <td className="py-2.5 text-right font-mono text-rose-600">
                    {stat.avg_max_drawdown_pct.toFixed(2)}%
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="rounded-2xl border border-neutral-200/90 bg-white p-6 shadow-[0_1px_3px_rgba(0,0,0,0.03)]">
          <h2 className="mb-3 text-sm font-bold text-neutral-900">Rejection Reason Breakdown</h2>
          {Object.keys(report.rejection_breakdown).length === 0 ? (
            <div className="text-xs text-neutral-500">No rejected orders in this simulation run.</div>
          ) : (
            <div className="space-y-2 text-xs">
              {Object.entries(report.rejection_breakdown).map(([code, cnt]) => (
                <div key={code} className="flex items-center justify-between rounded-xl bg-rose-50 px-3.5 py-2.5">
                  <span className="font-mono font-semibold text-rose-700">{code}</span>
                  <span className="font-bold text-neutral-900">{cnt}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="rounded-2xl border border-neutral-200/90 bg-white p-6 shadow-[0_1px_3px_rgba(0,0,0,0.03)]">
        <h2 className="mb-3 text-sm font-bold text-neutral-900">Recent Executed Trade Ledger</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-neutral-200 text-neutral-500">
              <tr>
                <th className="py-2.5">Date</th>
                <th className="py-2.5">Client</th>
                <th className="py-2.5">Side</th>
                <th className="py-2.5">Symbol</th>
                <th className="py-2.5 text-right">Qty</th>
                <th className="py-2.5 text-right">Exec Price</th>
                <th className="py-2.5 text-right">Slippage + Fee</th>
                <th className="py-2.5 text-right">Policy</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-100">
              {executions.map((e) => (
                <tr key={e.id} className="hover:bg-[#FEFCE8]/50">
                  <td className="py-2.5 text-neutral-500">{e.trade_date}</td>
                  <td className="py-2.5 font-bold text-neutral-900">{e.client_code}</td>
                  <td className={`py-2.5 font-bold ${e.side === 'BUY' ? 'text-emerald-600' : 'text-amber-600'}`}>
                    {e.side}
                  </td>
                  <td className="py-2.5 font-medium text-neutral-800">{e.symbol}</td>
                  <td className="py-2.5 text-right font-mono">{Number(e.quantity).toFixed(2)}</td>
                  <td className="py-2.5 text-right font-mono">{formatCurrency(e.execution_price)}</td>
                  <td className="py-2.5 text-right font-mono text-neutral-500">
                    {formatCurrency(Number(e.slippage_cost) + Number(e.transaction_fee))}
                  </td>
                  <td className="py-2.5 text-right text-neutral-500">v{e.policy_version}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
