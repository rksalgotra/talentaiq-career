import React from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Zap, ClipboardList, TrendingUp, Clock } from 'lucide-react'
import toast from 'react-hot-toast'
import { AppShell, PageHeader } from '../../components/shared/Layout'
import { StatCard, ScoreRing, StatusBadge, AgentToggle, EmptyState, Spinner } from '../../components/shared/UI'
import { careerApi } from '../../lib/api'
import { useAuthStore } from '../../store/auth'

export const DashboardPage: React.FC = () => {
  const { candidate, setPaused } = useAuthStore()
  const queryClient = useQueryClient()

  const { data: feed, isLoading: feedLoading } = useQuery({
    queryKey: ['match-feed'],
    queryFn: () => careerApi.getMatchFeed(5, 0).then(r => r.data),
  })

  const { data: tracker, isLoading: trackerLoading } = useQuery({
    queryKey: ['tracker-recent'],
    queryFn: () => careerApi.getTracker(undefined, 5, 0).then(r => r.data),
  })

  const toggleMutation = useMutation({
    mutationFn: () =>
      candidate?.is_paused ? careerApi.resumeAgent() : careerApi.pauseAgent(),
    onSuccess: () => {
      const nowPaused = !candidate?.is_paused
      setPaused(nowPaused)
      toast.success(nowPaused ? 'Agent paused.' : 'Agent resumed.')
    },
    onError: () => toast.error('Failed to toggle agent.'),
  })

  const totalApps = tracker?.applications?.length || 0
  const interviewCount = tracker?.applications?.filter(
    (a: any) => a.status === 'interview'
  ).length || 0
  const replyCount = tracker?.applications?.filter(
    (a: any) => ['replied', 'screening', 'interview', 'offer'].includes(a.status)
  ).length || 0

  return (
    <AppShell>
      <PageHeader
        title="Dashboard"
        subtitle={`Welcome back, ${candidate?.first_name || 'Candidate'}`}
        actions={
          <AgentToggle
            isPaused={candidate?.is_paused || false}
            onToggle={() => toggleMutation.mutate()}
            loading={toggleMutation.isPending}
          />
        }
      />

      {/* Stats */}
      <div className="grid grid-cols-4 gap-4 mb-8">
        <StatCard
          label="Applications sent"
          value={totalApps}
          sub="this month"
          icon={<ClipboardList size={18} />}
          color="text-brand-600"
        />
        <StatCard
          label="Recruiter replies"
          value={replyCount}
          sub={totalApps ? `${Math.round((replyCount / totalApps) * 100)}% response rate` : '—'}
          icon={<TrendingUp size={18} />}
          color="text-green-600"
        />
        <StatCard
          label="Interviews"
          value={interviewCount}
          sub="confirmed"
          icon={<Zap size={18} />}
          color="text-amber-600"
        />
        <StatCard
          label="New matches today"
          value={feed?.matches?.length || 0}
          sub="pending your approval"
          icon={<Clock size={18} />}
          color="text-purple-600"
        />
      </div>

      <div className="grid grid-cols-2 gap-6">
        {/* Top matches */}
        <div className="card p-6">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-base font-semibold text-gray-900">Top matches</h2>
            <a href="/matches" className="text-xs text-brand-600 hover:underline">
              View all
            </a>
          </div>
          {feedLoading ? (
            <div className="flex justify-center py-8"><Spinner /></div>
          ) : !feed?.matches?.length ? (
            <EmptyState
              icon={<Zap size={32} />}
              title="No matches yet"
              description="Upload your resume to start matching."
            />
          ) : (
            <div className="space-y-3">
              {feed.matches.map((m: any) => (
                <div key={m.match_id} className="flex items-center gap-3 p-3 rounded-lg border border-gray-100 hover:bg-gray-50 transition-colors">
                  <ScoreRing score={m.score} size={44} />
                  <div className="flex-1 min-w-0">
                    <p className="text-sm font-medium text-gray-900 truncate">{m.title}</p>
                    <p className="text-xs text-gray-500">{m.company} · {m.location || 'India'}</p>
                    {m.salary_display && (
                      <p className="text-xs text-green-600 mt-0.5">{m.salary_display}</p>
                    )}
                  </div>
                  <button
                    onClick={() => careerApi.approveMatch(m.match_id).then(() =>
                      queryClient.invalidateQueries({ queryKey: ['match-feed'] })
                    )}
                    className="btn-amber text-xs px-3 py-1"
                  >
                    Apply
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Recent applications */}
        <div className="card p-6">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-base font-semibold text-gray-900">Recent applications</h2>
            <a href="/tracker" className="text-xs text-brand-600 hover:underline">
              View all
            </a>
          </div>
          {trackerLoading ? (
            <div className="flex justify-center py-8"><Spinner /></div>
          ) : !tracker?.applications?.length ? (
            <EmptyState
              icon={<ClipboardList size={32} />}
              title="No applications yet"
              description="Approve a match to start applying."
            />
          ) : (
            <div className="space-y-3">
              {tracker.applications.map((a: any) => (
                <div key={a.application_id} className="flex items-center gap-3 p-3 rounded-lg border border-gray-100">
                  <div className="flex-1 min-w-0">
                    <p className="text-sm font-medium text-gray-900 truncate">{a.title}</p>
                    <p className="text-xs text-gray-500">{a.company}</p>
                  </div>
                  <StatusBadge status={a.status} />
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </AppShell>
  )
}
