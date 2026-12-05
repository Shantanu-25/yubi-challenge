import { useEffect, useState } from 'react'
import { StatusBadge } from '../components/StatusBadge'
import { apmsApi } from '../services/apiClient'
import type { ComplianceValidationResponse } from '../types/api'

export function CompliancePage() {
  const [rows, setRows] = useState<ComplianceValidationResponse[]>([])
  const [filter, setFilter] = useState<string>('')

  useEffect(() => {
    apmsApi.getComplianceValidations(filter || undefined, 200).then(setRows)
  }, [filter])

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-neutral-950">Compliance Enforcement Center</h1>
          <p className="text-xs text-neutral-500">
            Centralized 12-rule deterministic policy validations and audit trail
          </p>
        </div>
        <select
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          className="rounded-xl border border-neutral-200 bg-white px-3.5 py-2 text-sm font-medium text-neutral-800 shadow-sm focus:border-[#FACC15] focus:outline-none"
        >
          <option value="">All Decisions</option>
          <option value="APPROVED">Approved Only</option>
          <option value="REJECTED">Rejected Only</option>
        </select>
      </div>

      <div className="overflow-x-auto rounded-2xl border border-neutral-200/90 bg-white shadow-[0_1px_3px_rgba(0,0,0,0.03)]">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-neutral-200 bg-neutral-50/80 uppercase text-neutral-500">
            <tr>
              <th className="px-4 py-3.5">Client</th>
              <th className="px-4 py-3.5">Order</th>
              <th className="px-4 py-3.5">Policy</th>
              <th className="px-4 py-3.5">Decision</th>
              <th className="px-4 py-3.5">Explanation / Rejection Reasons</th>
              <th className="px-4 py-3.5">Validated At</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-neutral-100">
            {rows.map((v) => (
              <tr key={v.id} className="hover:bg-[#FEFCE8]/50">
                <td className="px-4 py-3 font-bold text-neutral-900">{v.client_code}</td>
                <td className="px-4 py-3 font-mono font-medium text-neutral-800">
                  {v.side} {Number(v.quantity).toFixed(2)} {v.symbol}
                </td>
                <td className="px-4 py-3 text-neutral-500">v{v.policy_version}</td>
                <td className="px-4 py-3">
                  <StatusBadge status={v.decision} />
                </td>
                <td className="px-4 py-3 text-neutral-600">
                  {v.rejection_reasons.length > 0 ? v.rejection_reasons.join(' | ') : v.explanation}
                </td>
                <td className="px-4 py-3 text-neutral-400">
                  {new Date(v.validated_at).toLocaleString()}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
