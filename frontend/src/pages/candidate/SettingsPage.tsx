import React, { useState } from 'react'
import { useQuery, useMutation } from '@tanstack/react-query'
import { Shield, Trash2 } from 'lucide-react'
import toast from 'react-hot-toast'
import { AppShell, PageHeader } from '../../components/shared/Layout'
import { Spinner } from '../../components/shared/UI'
import { careerApi } from '../../lib/api'
import { useAuthStore } from '../../store/auth'

export const SettingsPage: React.FC = () => {
  const { clearAuth } = useAuthStore()
  const [deleteConfirm, setDeleteConfirm] = useState(false)

  const { data: consent, isLoading } = useQuery({
    queryKey: ['consent'],
    queryFn: () => careerApi.getConsentStatus().then(r => r.data),
  })

  const exportMutation = useMutation({
    mutationFn: () => careerApi.exportData(),
    onSuccess: (res) => {
      const blob = new Blob([JSON.stringify(res.data, null, 2)], { type: 'application/json' })
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = `talentaiq-career-data-export.json`
      a.click()
      toast.success('Data exported successfully.')
    },
    onError: () => toast.error('Export failed. Try again.'),
  })

  const deleteMutation = useMutation({
    mutationFn: () => careerApi.deleteAccount(),
    onSuccess: () => {
      toast.success('Account deletion scheduled. You will be signed out.')
      setTimeout(() => clearAuth(), 2000)
    },
    onError: () => toast.error('Deletion request failed. Try again.'),
  })

  return (
    <AppShell>
      <PageHeader title="Settings" subtitle="Manage your account and data preferences" />

      <div className="max-w-2xl space-y-6">

        {/* Consent status */}
        <div className="card p-6">
          <div className="flex items-center gap-2 mb-4">
            <Shield size={16} className="text-brand-600" />
            <h2 className="text-base font-semibold text-gray-900">Data permissions (DPDP 2023)</h2>
          </div>
          {isLoading ? <Spinner /> : (
            <div className="space-y-2">
              {consent?.consent_status && Object.entries(consent.consent_status).map(([purpose, active]) => (
                <div key={purpose} className="flex items-center justify-between py-2 border-b border-gray-50 last:border-0">
                  <span className="text-sm text-gray-700 capitalize">
                    {purpose.replace(/_/g, ' ')}
                  </span>
                  <span className={active ? 'badge-green' : 'badge-gray'}>
                    {active ? 'Granted' : 'Revoked'}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Data export */}
        <div className="card p-6">
          <h2 className="text-base font-semibold text-gray-900 mb-1">Export my data</h2>
          <p className="text-sm text-gray-500 mb-4">
            Download all data held about you as JSON. Your right under DPDP 2023.
          </p>
          <button
            onClick={() => exportMutation.mutate()}
            disabled={exportMutation.isPending}
            className="btn-secondary flex items-center gap-2"
          >
            {exportMutation.isPending && <Spinner size={14} />}
            Download data export
          </button>
        </div>

        {/* Delete account */}
        <div className="card p-6 border-red-100">
          <div className="flex items-center gap-2 mb-1">
            <Trash2 size={16} className="text-red-500" />
            <h2 className="text-base font-semibold text-gray-900">Delete account</h2>
          </div>
          <p className="text-sm text-gray-500 mb-4">
            Your account and all data will be permanently deleted within 30 days.
            Consent records are retained for 1 year as required by DPDP 2023.
          </p>
          {!deleteConfirm ? (
            <button
              onClick={() => setDeleteConfirm(true)}
              className="btn-danger"
            >
              Request account deletion
            </button>
          ) : (
            <div className="bg-red-50 border border-red-200 rounded-lg p-4">
              <p className="text-sm font-medium text-red-800 mb-3">
                Are you sure? This cannot be undone.
              </p>
              <div className="flex gap-3">
                <button onClick={() => setDeleteConfirm(false)} className="btn-secondary">
                  Cancel
                </button>
                <button
                  onClick={() => deleteMutation.mutate()}
                  disabled={deleteMutation.isPending}
                  className="btn-danger flex items-center gap-2"
                >
                  {deleteMutation.isPending && <Spinner size={14} className="text-white" />}
                  Yes, delete my account
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </AppShell>
  )
}
