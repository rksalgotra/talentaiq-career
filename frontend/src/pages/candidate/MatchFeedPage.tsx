import React, { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Zap, CheckCircle, XCircle, Filter } from 'lucide-react'
import toast from 'react-hot-toast'
import { AppShell, PageHeader } from '../../components/shared/Layout'
import { ScoreRing, EmptyState, Spinner } from '../../components/shared/UI'
import { careerApi } from '../../lib/api'

const SOURCE_LABEL: Record<string, string> = {
  naukri: 'Naukri',
  linkedin: 'LinkedIn',
  iimjobs: 'iimjobs',
  foundit: 'foundit',
  direct_career_page: 'Direct',
  indeed_india: 'Indeed',
}

export const MatchFeedPage: React.FC = () => {
  const queryClient = useQueryClient()
  const [offset, setOffset] = useState(0)
  const limit = 20

  const { data, isLoading } = useQuery({
    queryKey: ['match-feed', offset],
    queryFn: () => careerApi.getMatchFeed(limit, offset).then(r => r.data),
  })

  const approveMutation = useMutation({
    mutationFn: (matchId: string) => careerApi.approveMatch(matchId),
    onSuccess: () => {
      toast.success('Queued for application!')
      queryClient.invalidateQueries({ queryKey: ['match-feed'] })
    },
    onError: () => toast.error('Failed to queue. Try again.'),
  })

  const skipMutation = useMutation({
    mutationFn: (matchId: string) => careerApi.skipMatch(matchId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['match-feed'] })
    },
  })

  const matches = data?.matches || []

  return (
    <AppShell>
      <PageHeader
        title="Match Feed"
        subtitle="New roles matched to your profile — approve to apply"
        actions={
          <button className="btn-secondary flex items-center gap-2">
            <Filter size={14} /> Filters
          </button>
        }
      />

      {isLoading ? (
        <div className="flex justify-center py-20"><Spinner size={32} /></div>
      ) : !matches.length ? (
        <EmptyState
          icon={<Zap size={40} />}
          title="No new matches"
          description="All caught up! New matches appear here as soon as the agent detects them."
        />
      ) : (
        <>
          <div className="space-y-3">
            {matches.map((m: any) => (
              <div
                key={m.match_id}
                className="card p-5 flex items-start gap-4 hover:shadow-md transition-shadow"
              >
                {/* Score */}
                <ScoreRing score={m.score} size={52} />

                {/* Details */}
                <div className="flex-1 min-w-0">
                  <div className="flex items-start justify-between gap-4">
                    <div>
                      <h3 className="text-sm font-semibold text-gray-900">{m.title}</h3>
                      <p className="text-sm text-gray-600 mt-0.5">{m.company}</p>
                    </div>
                    <span className="badge-gray flex-shrink-0">
                      {SOURCE_LABEL[m.source] || m.source}
                    </span>
                  </div>

                  <div className="flex items-center gap-4 mt-2 text-xs text-gray-500">
                    {m.location && <span>📍 {m.location}</span>}
                    {m.work_mode && <span>🏠 {m.work_mode}</span>}
                    {m.salary_display && <span className="text-green-600 font-medium">₹ {m.salary_display}</span>}
                    {m.detected_at && (
                      <span>
                        {new Date(m.detected_at).toLocaleDateString('en-IN', {
                          day: 'numeric', month: 'short',
                        })}
                      </span>
                    )}
                  </div>

                  {/* Score breakdown */}
                  {m.score_breakdown && (
                    <div className="flex items-center gap-3 mt-2">
                      {Object.entries(m.score_breakdown)
                        .filter(([k]) => !['final', 'vector'].includes(k))
                        .map(([k, v]) => (
                          <span key={k} className={`text-xs px-1.5 py-0.5 rounded ${v ? 'bg-green-50 text-green-700' : 'bg-red-50 text-red-600'}`}>
                            {k}
                          </span>
                        ))}
                    </div>
                  )}
                </div>

                {/* Actions */}
                <div className="flex items-center gap-2 flex-shrink-0">
                  <button
                    onClick={() => skipMutation.mutate(m.match_id)}
                    disabled={skipMutation.isPending}
                    className="p-2 text-gray-400 hover:text-red-500 hover:bg-red-50 rounded-lg transition-colors"
                    title="Skip"
                  >
                    <XCircle size={20} />
                  </button>
                  <button
                    onClick={() => approveMutation.mutate(m.match_id)}
                    disabled={approveMutation.isPending}
                    className="btn-amber flex items-center gap-2"
                  >
                    <CheckCircle size={15} />
                    Apply
                  </button>
                </div>
              </div>
            ))}
          </div>

          {/* Pagination */}
          <div className="flex items-center justify-between mt-6">
            <button
              onClick={() => setOffset(Math.max(0, offset - limit))}
              disabled={offset === 0}
              className="btn-secondary"
            >
              Previous
            </button>
            <span className="text-sm text-gray-500">
              Showing {offset + 1}–{offset + matches.length}
            </span>
            <button
              onClick={() => setOffset(offset + limit)}
              disabled={matches.length < limit}
              className="btn-secondary"
            >
              Next
            </button>
          </div>
        </>
      )}
    </AppShell>
  )
}
