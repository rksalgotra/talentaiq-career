import React from 'react'
import clsx from 'clsx'
import { Loader2 } from 'lucide-react'

// ── Spinner ───────────────────────────────────────────────────────────────────
export const Spinner: React.FC<{ size?: number; className?: string }> = ({
  size = 16, className,
}) => (
  <Loader2 size={size} className={clsx('animate-spin text-brand-600', className)} />
)

// ── Loading screen ────────────────────────────────────────────────────────────
export const LoadingScreen: React.FC = () => (
  <div className="min-h-screen flex items-center justify-center bg-gray-50">
    <div className="text-center">
      <Spinner size={32} className="mx-auto mb-3" />
      <p className="text-sm text-gray-500">Loading...</p>
    </div>
  </div>
)

// ── Empty state ───────────────────────────────────────────────────────────────
interface EmptyProps {
  icon?: React.ReactNode
  title: string
  description?: string
  action?: React.ReactNode
}
export const EmptyState: React.FC<EmptyProps> = ({ icon, title, description, action }) => (
  <div className="flex flex-col items-center justify-center py-16 text-center">
    {icon && <div className="mb-4 text-gray-300">{icon}</div>}
    <h3 className="text-base font-semibold text-gray-900">{title}</h3>
    {description && <p className="mt-1 text-sm text-gray-500 max-w-sm">{description}</p>}
    {action && <div className="mt-4">{action}</div>}
  </div>
)

// ── Match score ring ──────────────────────────────────────────────────────────
export const ScoreRing: React.FC<{ score: number; size?: number }> = ({
  score, size = 48,
}) => {
  const pct = Math.round(score * 100)
  const radius = 18
  const circumference = 2 * Math.PI * radius
  const offset = circumference - (pct / 100) * circumference
  const color = pct >= 80 ? '#10b981' : pct >= 65 ? '#f59e0b' : '#6b7280'

  return (
    <div className="relative inline-flex items-center justify-center" style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox="0 0 44 44">
        <circle cx="22" cy="22" r={radius} fill="none" stroke="#f3f4f6" strokeWidth="4" />
        <circle
          cx="22" cy="22" r={radius}
          fill="none" stroke={color} strokeWidth="4"
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          transform="rotate(-90 22 22)"
          className="score-ring"
          style={{ '--score-offset': offset } as React.CSSProperties}
        />
      </svg>
      <span
        className="absolute text-xs font-bold"
        style={{ color }}
      >
        {pct}%
      </span>
    </div>
  )
}

// ── Status badge ──────────────────────────────────────────────────────────────
const STATUS_MAP: Record<string, string> = {
  queued:    'badge-queued',
  tailoring: 'badge-yellow',
  applying:  'badge-yellow',
  applied:   'badge-applied',
  viewed:    'badge-viewed',
  replied:   'badge-replied',
  screening: 'badge-screening',
  interview: 'badge-interview',
  offer:     'badge-offer',
  rejected:  'badge-rejected',
  withdrawn: 'badge-gray',
  failed:    'badge-failed',
}

export const StatusBadge: React.FC<{ status: string }> = ({ status }) => (
  <span className={clsx(STATUS_MAP[status] || 'badge-gray')}>
    {status.charAt(0).toUpperCase() + status.slice(1)}
  </span>
)

// ── Card ──────────────────────────────────────────────────────────────────────
export const Card: React.FC<{
  children: React.ReactNode
  className?: string
  onClick?: () => void
}> = ({ children, className, onClick }) => (
  <div
    className={clsx('card p-6', onClick && 'cursor-pointer hover:shadow-md transition-shadow', className)}
    onClick={onClick}
  >
    {children}
  </div>
)

// ── Stat card ─────────────────────────────────────────────────────────────────
export const StatCard: React.FC<{
  label: string
  value: string | number
  sub?: string
  icon?: React.ReactNode
  color?: string
}> = ({ label, value, sub, icon, color = 'text-brand-600' }) => (
  <div className="card p-5">
    <div className="flex items-center justify-between mb-3">
      <p className="text-sm font-medium text-gray-500">{label}</p>
      {icon && <div className={clsx('p-2 rounded-lg bg-gray-50', color)}>{icon}</div>}
    </div>
    <p className={clsx('text-2xl font-bold', color)}>{value}</p>
    {sub && <p className="text-xs text-gray-400 mt-1">{sub}</p>}
  </div>
)

// ── Agent toggle button ───────────────────────────────────────────────────────
export const AgentToggle: React.FC<{
  isPaused: boolean
  onToggle: () => void
  loading?: boolean
}> = ({ isPaused, onToggle, loading }) => (
  <button
    onClick={onToggle}
    disabled={loading}
    className={clsx(
      'inline-flex items-center gap-2 px-4 py-2 rounded-lg text-sm font-medium transition-all',
      isPaused
        ? 'bg-green-600 hover:bg-green-700 text-white'
        : 'bg-amber-500 hover:bg-amber-600 text-white',
      loading && 'opacity-50 cursor-not-allowed'
    )}
  >
    {loading ? (
      <Spinner size={14} className="text-white" />
    ) : (
      <span className={clsx('w-2 h-2 rounded-full', isPaused ? 'bg-green-300' : 'bg-amber-300 pulse-dot')} />
    )}
    {isPaused ? 'Resume Agent' : 'Pause Agent'}
  </button>
)
