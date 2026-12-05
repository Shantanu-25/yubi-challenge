import { useEffect, useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import { Bell, Menu, X } from 'lucide-react'
import { apmsApi } from '../services/apiClient'
import type { DashboardSummary } from '../types/api'

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard' },
  { to: '/clients', label: 'Balances' },
  { to: '/agents', label: 'Agents' },
  { to: '/compliance', label: 'Compliance' },
  { to: '/reports', label: 'Reports' },
  { to: '/simulation', label: 'Schedule' },
]

export function DashboardLayout() {
  const [summary, setSummary] = useState<DashboardSummary | null>(null)
  const [mobileOpen, setMobileOpen] = useState(false)

  useEffect(() => {
    const load = () => apmsApi.getDashboardSummary().then(setSummary).catch(() => {})
    load()
    const id = setInterval(load, 5000)
    return () => clearInterval(id)
  }, [])

  return (
    <div className="min-h-screen bg-[#FDE047] p-2 sm:p-4 lg:p-6">
      <div className="mx-auto min-h-[calc(100vh-3rem)] max-w-[1440px] overflow-hidden rounded-[24px] border-2 border-neutral-900 bg-white shadow-xl">
        {/* Top Navigation Bar matching reference */}
        <header className="flex h-16 items-center justify-between border-b border-neutral-200 bg-white px-4 sm:px-8">
          <div className="flex items-center gap-6 lg:gap-8">
            {/* Overlapping geometric black/yellow brand mark */}
            <NavLink to="/" className="flex items-center gap-2.5">
              <div className="relative flex h-7 w-10 items-center">
                <span className="h-5 w-5 rounded-full bg-[#FACC15]" />
                <span className="-ml-2 h-5 w-5 rounded-full bg-neutral-950" />
              </div>
              <span className="hidden text-sm font-bold tracking-tight text-neutral-950 sm:inline">
                APMS
              </span>
            </NavLink>

            <nav className="hidden h-16 items-stretch md:flex">
              {NAV_ITEMS.map(({ to, label }) => (
                <NavLink
                  key={to}
                  to={to}
                  end={to === '/'}
                  className={({ isActive }) =>
                    `flex items-center px-5 text-sm transition ${
                      isActive
                        ? 'bg-[#FDE047] font-semibold text-neutral-950'
                        : 'font-medium text-neutral-500 hover:text-neutral-950'
                    }`
                  }
                >
                  {label}
                </NavLink>
              ))}
            </nav>
          </div>

          <div className="flex items-center gap-3">
            <NavLink
              to="/compliance"
              title={`Compliance breaches: ${summary?.compliance_violations_executed ?? 0}`}
              className="relative flex h-9 w-9 items-center justify-center rounded-full text-neutral-500 hover:bg-neutral-100 hover:text-neutral-900"
            >
              <Bell className="h-4 w-4" />
              <span className="absolute right-1 top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-[#FACC15] px-1 text-[10px] font-bold text-neutral-950">
                {summary?.compliance_violations_executed ?? 0}
              </span>
            </NavLink>

            <NavLink
              to="/simulation"
              title={`Simulation: ${summary?.simulation_status ?? 'IDLE'} (${summary?.current_day_index ?? 0}/${summary?.total_days ?? 504})`}
              className="flex h-9 w-9 items-center justify-center rounded-full bg-[#FDE047] text-xs font-bold text-neutral-950 shadow-sm"
            >
              W
            </NavLink>

            <button
              type="button"
              onClick={() => setMobileOpen((v) => !v)}
              className="rounded-lg p-1.5 text-neutral-600 hover:bg-neutral-100 md:hidden"
              aria-label="Toggle navigation"
            >
              {mobileOpen ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
            </button>
          </div>
        </header>

        {mobileOpen && (
          <nav className="flex flex-wrap gap-1 border-b border-neutral-200 bg-neutral-50 px-4 py-2 md:hidden">
            {NAV_ITEMS.map(({ to, label }) => (
              <NavLink
                key={to}
                to={to}
                end={to === '/'}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  `rounded-lg px-3 py-1.5 text-xs font-medium ${
                    isActive ? 'bg-[#FDE047] font-semibold text-neutral-950' : 'text-neutral-600'
                  }`
                }
              >
                {label}
              </NavLink>
            ))}
          </nav>
        )}

        <main className="bg-[#FAFAFB] p-5 sm:p-8">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
