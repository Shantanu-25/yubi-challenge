interface StatusBadgeProps {
  status: string
}

const STYLE_MAP: Record<string, string> = {
  APPROVED: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  EXECUTED: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  SUCCESS: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  COMPLETED: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  ACTIVE: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  RUNNING: 'bg-[#FEF9C3] text-neutral-900 border-[#FDE047]',
  PENDING: 'bg-amber-50 text-amber-800 border-amber-200',
  PAUSED: 'bg-amber-50 text-amber-800 border-amber-200',
  MODERATE: 'bg-[#FEF9C3] text-neutral-900 border-[#FDE047]',
  CONSERVATIVE: 'bg-neutral-100 text-neutral-800 border-neutral-300',
  AGGRESSIVE: 'bg-neutral-900 text-white border-neutral-900',
  REJECTED: 'bg-rose-50 text-rose-700 border-rose-200',
  FAILED: 'bg-rose-50 text-rose-700 border-rose-200',
}

export function StatusBadge({ status }: StatusBadgeProps) {
  const cls = STYLE_MAP[status] || 'bg-neutral-100 text-neutral-700 border-neutral-200'
  return (
    <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold tracking-wide ${cls}`}>
      {status}
    </span>
  )
}
