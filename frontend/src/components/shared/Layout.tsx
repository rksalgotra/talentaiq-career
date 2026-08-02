import React from 'react'
import { Link, useLocation } from 'react-router-dom'
import clsx from 'clsx'
import {
  LayoutDashboard, FileText, ClipboardList,
  LogOut, Settings, ChevronRight, Zap,
  Users, CreditCard, Bell,
} from 'lucide-react'
import { useAuthStore } from '../../store/auth'

interface NavItem {
  label: string
  href: string
  icon: React.ReactNode
  badge?: number
}

const NAV_ITEMS: NavItem[] = [
  { label: 'Dashboard',    href: '/dashboard',    icon: <LayoutDashboard size={18} /> },
  { label: 'Match Feed',   href: '/matches',      icon: <Zap size={18} /> },
  { label: 'Applications', href: '/tracker',      icon: <ClipboardList size={18} /> },
  { label: 'My Profile',   href: '/profile',      icon: <FileText size={18} /> },
  { label: 'Referrals',    href: '/referrals',    icon: <Users size={18} /> },
  { label: 'Alerts',       href: '/alerts',       icon: <Bell size={18} /> },
  { label: 'Billing',      href: '/billing',      icon: <CreditCard size={18} /> },
]

// ── Sidebar ───────────────────────────────────────────────────────────────────
export const Sidebar: React.FC = () => {
  const { pathname } = useLocation()
  const { candidate, clearAuth } = useAuthStore()

  return (
    <aside className="w-64 bg-gray-900 text-white flex flex-col h-screen sticky top-0">

      {/* Logo — matches Enterprise header pattern */}
      <div className="px-6 py-5 border-b border-gray-800">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-brand-600 flex items-center justify-center">
            <span className="text-white font-bold text-sm">T</span>
          </div>
          <div>
            <h1 className="font-bold text-white text-sm">TalentAIQ</h1>
            <p className="text-xs text-gray-400">Career Agent</p>
          </div>
        </div>
      </div>

      {/* Candidate chip — mirrors Enterprise user chip */}
      <div className="px-4 py-3 border-b border-gray-800">
        <div className="flex items-center gap-2 bg-gray-800 rounded-lg px-3 py-2">
          <div className="w-7 h-7 rounded-full bg-brand-700 flex items-center justify-center">
            <span className="text-xs font-bold text-white">
              {candidate?.first_name?.[0]?.toUpperCase() || 'C'}
            </span>
          </div>
          <div className="flex-1 min-w-0">
            <p className="text-xs font-medium text-white truncate">
              {candidate
                ? `${candidate.first_name} ${candidate.last_name}`
                : 'Candidate'}
            </p>
            <p className="text-xs text-gray-400 capitalize">
              {candidate?.plan || 'free'} plan
            </p>
          </div>
          {/* Agent status indicator */}
          {candidate && (
            <div
              className={clsx(
                'w-2 h-2 rounded-full pulse-dot',
                candidate.is_paused ? 'bg-amber-400' : 'bg-green-400'
              )}
              title={candidate.is_paused ? 'Agent paused' : 'Agent active'}
            />
          )}
        </div>
      </div>

      {/* Nav — identical pattern to Enterprise */}
      <nav className="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
        {NAV_ITEMS.map((item) => {
          const active =
            pathname === item.href ||
            pathname.startsWith(item.href + '/')
          return (
            <Link
              key={item.href}
              to={item.href}
              className={clsx(
                'flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm font-medium transition-all',
                active
                  ? 'bg-brand-600 text-white shadow-lg shadow-brand-900/30'
                  : 'text-gray-400 hover:text-white hover:bg-gray-800'
              )}
            >
              {item.icon}
              <span className="flex-1">{item.label}</span>
              {item.badge !== undefined && (
                <span className="bg-brand-500 text-white text-xs rounded-full w-5 h-5 flex items-center justify-center">
                  {item.badge}
                </span>
              )}
              {active && <ChevronRight size={14} className="text-brand-300" />}
            </Link>
          )
        })}
      </nav>

      {/* Footer — identical to Enterprise */}
      <div className="p-3 border-t border-gray-800 space-y-1">
        <Link
          to="/settings"
          className="flex items-center gap-3 px-3 py-2 rounded-xl text-sm text-gray-400 hover:text-white hover:bg-gray-800 transition-all"
        >
          <Settings size={16} /> Settings
        </Link>
        <button
          onClick={clearAuth}
          className="w-full flex items-center gap-3 px-3 py-2 rounded-xl text-sm text-gray-400 hover:text-red-400 hover:bg-gray-800 transition-all"
        >
          <LogOut size={16} /> Sign out
        </button>
      </div>
    </aside>
  )
}

// ── Page Header — identical to Enterprise ─────────────────────────────────────
interface HeaderProps {
  title: string
  subtitle?: string
  actions?: React.ReactNode
}
export const PageHeader: React.FC<HeaderProps> = ({ title, subtitle, actions }) => (
  <div className="flex items-center justify-between mb-6">
    <div>
      <h1 className="text-2xl font-bold text-gray-900">{title}</h1>
      {subtitle && <p className="mt-0.5 text-sm text-gray-500">{subtitle}</p>}
    </div>
    {actions && <div className="flex items-center gap-3">{actions}</div>}
  </div>
)

// ── App Shell — identical to Enterprise ──────────────────────────────────────
export const AppShell: React.FC<{ children: React.ReactNode }> = ({ children }) => (
  <div className="flex h-screen overflow-hidden">
    <Sidebar />
    <main className="flex-1 overflow-y-auto bg-gray-50">
      <div className="p-8">{children}</div>
    </main>
  </div>
)
