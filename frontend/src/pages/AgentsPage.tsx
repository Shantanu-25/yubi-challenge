import { useEffect, useState } from 'react'
import { StatusBadge } from '../components/StatusBadge'
import { apmsApi } from '../services/apiClient'
import type { AgentLogResponse, AgentStatusSummary } from '../types/api'

export function AgentsPage() {
  const [statuses, setStatuses] = useState<AgentStatusSummary[]>([])
  const [logs, setLogs] = useState<AgentLogResponse[]>([])

  const load = async () => {
    const [s, l] = await Promise.all([apmsApi.getAgentsStatus(), apmsApi.getAgentLogs(undefined, 80)])
    setStatuses(s)
    setLogs(l)
  }

  useEffect(() => {
    load()
    const timer = setInterval(load, 4000)
    return () => clearInterval(timer)
  }, [])

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-neutral-950">LangGraph Multi-Agent Monitor</h1>
        <p className="text-xs text-neutral-500">
          Sequential fail-closed pipeline: Profiling → Market → Strategy → Risk → Compliance → Execution → Monitoring
        </p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {statuses.map((s) => (
          <div
            key={s.agent_name}
            className="rounded-2xl border border-neutral-200/90 bg-white p-5 shadow-[0_1px_3px_rgba(0,0,0,0.03)]"
          >
            <div className="flex items-center justify-between gap-2">
              <div className="truncate text-sm font-bold text-neutral-900">{s.agent_name}</div>
              <StatusBadge status={s.last_status} />
            </div>
            <div className="mt-4 grid grid-cols-3 gap-2 text-xs">
              <div>
                <div className="text-neutral-400">Runs</div>
                <div className="font-mono font-semibold text-neutral-900">{s.total_runs}</div>
              </div>
              <div>
                <div className="text-neutral-400">Errors</div>
                <div className="font-mono font-semibold text-rose-600">{s.failure_count}</div>
              </div>
              <div>
                <div className="text-neutral-400">Avg ms</div>
                <div className="font-mono font-semibold text-neutral-900">{s.avg_duration_ms.toFixed(2)}</div>
              </div>
            </div>
          </div>
        ))}
      </div>

      <div className="rounded-2xl border border-neutral-200/90 bg-white p-6 shadow-[0_1px_3px_rgba(0,0,0,0.03)]">
        <h2 className="mb-4 text-sm font-bold text-neutral-900">Recent Agent Execution Trace</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-neutral-200 bg-neutral-50/80 uppercase text-neutral-500">
              <tr>
                <th className="px-3 py-2.5">Date</th>
                <th className="px-3 py-2.5">Agent</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-3 py-2.5 text-right">Duration</th>
                <th className="px-3 py-2.5">Output Summary</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-neutral-100">
              {logs.map((l) => (
                <tr key={l.id} className="hover:bg-[#FEFCE8]/50">
                  <td className="px-3 py-2.5 text-neutral-500">{l.trade_date}</td>
                  <td className="px-3 py-2.5 font-semibold text-neutral-900">{l.agent_name}</td>
                  <td className="px-3 py-2.5">
                    <StatusBadge status={l.status} />
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-neutral-700">
                    {l.duration_ms.toFixed(2)} ms
                  </td>
                  <td className="px-3 py-2.5 font-mono text-neutral-500">
                    {l.error_message || JSON.stringify(l.output_summary)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
