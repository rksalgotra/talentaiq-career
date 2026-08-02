import React, { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ClipboardList, ExternalLink } from 'lucide-react'
import { AppShell, PageHeader } from '../../components/shared/Layout'
import { StatusBadge, EmptyState, Spinner } from '../../components/shared/UI'
import { careerApi } from '../../lib/api'

const STATUS_FILTERS = [
  { value: '', label: 'All' },
  { value: 'queued', label: 'Queued' },
  { value: 'applied', label: 'Applied' },
  { value: 'viewed', label: 'Viewed' },
  { value: 'replied', label: 'Replied' },
  { value: 'screening', label: 'Screening' },
  { value: 'interview', label: 'Interview' },
  { value: 'offer', label: 'Offer' },
  { value: 'rejected', label: 'Rejected' },
]

export const TrackerPage: React.FC = () => {
  const [status, setStatus] = useState('')
  const [offset, setOffset] = useState(0)
  const limit = 20

  const { data, isLoading } = useQuery({
    queryKey: ['tracker', status, offset],
    queryFn: () =>
      careerApi.getTracker(status || undefined, limit, offset).then(r => r.data),
  })

  const applications = data?.applications || []

  return (
    <AppShell>
      <PageHeader
        title="Application Tracker"
        subtitle="Every application your agent has submitted"
      />

      {/* Status filter tabs */}
      <div className="flex items-center gap-2 mb-6 flex-wrap">
        {STATUS_FILTERS.map(f => (
          <button
            key={f.value}
            onClick={() => { setStatus(f.value); setOffset(0) }}
            className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-colors
              ${status === f.value
                ? 'bg-brand-600 text-white'
                : 'bg-white text-gray-600 border border-gray-200 hover:bg-gray-50'
              }`}
          >
            {f.label}
          </button>
        ))}
      </div>

      {isLoading ? (
        <div className="flex justify-center py-20"><Spinner size={32} /></div>
      ) : !applications.length ? (
        <EmptyState
          icon={<ClipboardList size={40} />}
          title="No applications found"
          description={status ? `No ${status} applications yet.` : 'Your applications will appear here once the agent starts applying.'}
        />
      ) : (
        <>
          {/* Table */}
          <div className="card overflow-hidden">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-gray-100 bg-gray-50">
                  <th className="text-left px-4 py-3 text-xs font-semibold text-gray-500 uppercase tracking-wide">Role</th>
                  <th className="text-left px-4 py-3 text-xs font-semibold text-gray-500 uppercase tracking-wide">Company</th>
                  <th className="text-left px-4 py-3 text-xs font-semibold text-gray-500 uppercase tracking-wide">Source</th>
                  <th className="text-left px-4 py-3 text-xs font-semibold text-gray-500 uppercase tracking-wide">Score</th>
                  <th className="text-left px-4 py-3 text-xs font-semibold text-gray-500 uppercase tracking-wide">Status</th>
                  <th className="text-left px-4 py-3 text-xs font-semibold text-gray-500 uppercase tracking-wide">Applied</th>
                  <th className="text-left px-4 py-3 text-xs font-semibold text-gray-500 uppercase tracking-wide">Reply</th>
                  <th className="px-4 py-3"></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-50">
                {applications.map((a: any) => (
                  <tr key={a.application_id} className="hover:bg-gray-50 transition-colors">
                    <td className="px-4 py-3 font-medium text-gray-900 max-w-[200px] truncate">
                      {a.title}
                    </td>
                    <td className="px-4 py-3 text-gray-600">{a.company}</td>
                    <td className="px-4 py-3">
                      <span className="badge-gray capitalize">{a.source}</span>
                    </td>
                    <td className="px-4 py-3">
                      {a.match_score ? (
                        <span className={`text-xs font-bold ${
                          a.match_score >= 0.8 ? 'text-green-600'
                          : a.match_score >= 0.65 ? 'text-amber-600'
                          : 'text-gray-500'
                        }`}>
                          {Math.round(a.match_score * 100)}%
                        </span>
                      ) : '—'}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge status={a.status} />
                    </td>
                    <td className="px-4 py-3 text-gray-500 text-xs">
                      {a.applied_at
                        ? new Date(a.applied_at).toLocaleDateString('en-IN', {
                            day: 'numeric', month: 'short',
                          })
                        : '—'}
                    </td>
                    <td className="px-4 py-3">
                      {a.recruiter_replied ? (
                        <span className={`text-xs font-medium ${
                          a.recruiter_sentiment === 'positive' ? 'text-green-600'
                          : a.recruiter_sentiment === 'negative' ? 'text-red-500'
                          : 'text-amber-600'
                        }`}>
                          {a.recruiter_sentiment || 'replied'}
                        </span>
                      ) : (
                        <span className="text-xs text-gray-400">—</span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <button
                        onClick={() => window.open(`/tracker/${a.application_id}`, '_blank')}
                        className="p-1 text-gray-400 hover:text-brand-600 rounded"
                      >
                        <ExternalLink size={14} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          <div className="flex items-center justify-between mt-4">
            <button
              onClick={() => setOffset(Math.max(0, offset - limit))}
              disabled={offset === 0}
              className="btn-secondary text-sm"
            >
              Previous
            </button>
            <span className="text-sm text-gray-500">
              Showing {offset + 1}–{offset + applications.length}
            </span>
            <button
              onClick={() => setOffset(offset + limit)}
              disabled={applications.length < limit}
              className="btn-secondary text-sm"
            >
              Next
            </button>
          </div>
        </>
      )}
    </AppShell>
  )
}
