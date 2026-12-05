import type { ReactNode } from 'react'

interface KpiCardProps {
  title: string
  value: string | number
  subtitle?: string
  accent?: 'default' | 'emerald' | 'rose' | 'amber' | 'sky'
  icon?: ReactNode
}

const ACCENT_MAP = {
  default: 'border-neutral-200/90',
  emerald: 'border-emerald-200',
  rose: 'border-rose-200',
  amber: 'border-[#FDE047]',
  sky: 'border-neutral-200/90',
}

export function KpiCard({ title, value, subtitle, accent = 'default', icon }: KpiCardProps) {
  return (
    <div className={`rounded-2xl border bg-white p-5 shadow-[0_1px_3px_rgba(0,0,0,0.03)] ${ACCENT_MAP[accent]}`}>
      <div className="flex items-center justify-between text-xs font-medium text-neutral-500">
        <span>{title}</span>
        {icon && (
          <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#FEF9C3] text-neutral-900">
            {icon}
          </span>
        )}
      </div>
      <div className="mt-2.5 text-2xl font-bold tracking-tight text-neutral-900">{value}</div>
      {subtitle && <div className="mt-1 text-xs text-neutral-500">{subtitle}</div>}
    </div>
  )
}
