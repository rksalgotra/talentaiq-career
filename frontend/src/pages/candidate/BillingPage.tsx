// BillingPage.tsx
import React from 'react'
import { useQuery } from '@tanstack/react-query'
import { Zap } from 'lucide-react'
import { AppShell, PageHeader } from '../../components/shared/Layout'
import { Spinner } from '../../components/shared/UI'
import { careerApi } from '../../lib/api'

const PLANS = [
  { key: 'starter', label: 'Starter', price: '₹299', apps: '300 apps/month', color: 'border-gray-200' },
  { key: 'pro',     label: 'Pro',     price: '₹599', apps: '900 apps/month', color: 'border-brand-400', highlight: true },
  { key: 'power',   label: 'Power',   price: '₹1,199', apps: '3,000 apps/month', color: 'border-gray-200' },
]

export const BillingPage: React.FC = () => {
  const { data: billing, isLoading } = useQuery({
    queryKey: ['billing'],
    queryFn: () => careerApi.getBilling().then(r => r.data),
  })

  return (
    <AppShell>
      <PageHeader title="Billing" subtitle="Manage your plan and usage" />

      {isLoading ? (
        <div className="flex justify-center py-20"><Spinner size={32} /></div>
      ) : (
        <>
          {/* Usage */}
          <div className="card p-6 mb-6">
            <div className="flex items-center gap-3 mb-4">
              <Zap size={18} className="text-brand-600" />
              <h2 className="text-base font-semibold text-gray-900">This month's usage</h2>
              <span className="badge-blue capitalize ml-auto">{billing?.plan || 'free'} plan</span>
            </div>
            <div className="flex items-center gap-4">
              <div className="flex-1">
                <div className="flex justify-between text-sm mb-1">
                  <span className="text-gray-500">Applications used</span>
                  <span className="font-semibold">{billing?.applications_used || 0} / {billing?.applications_limit || 10}</span>
                </div>
                <div className="w-full bg-gray-100 rounded-full h-2">
                  <div
                    className="bg-brand-600 h-2 rounded-full transition-all"
                    style={{ width: `${Math.min(100, ((billing?.applications_used || 0) / (billing?.applications_limit || 10)) * 100)}%` }}
                  />
                </div>
              </div>
              <div className="text-right">
                <p className="text-2xl font-bold text-brand-600">{billing?.remaining || 0}</p>
                <p className="text-xs text-gray-500">remaining</p>
              </div>
            </div>
          </div>

          {/* Plans */}
          <h2 className="text-base font-semibold text-gray-900 mb-4">Available plans</h2>
          <div className="grid grid-cols-3 gap-4">
            {PLANS.map(plan => (
              <div
                key={plan.key}
                className={`card p-6 border-2 ${plan.highlight ? 'border-brand-400 shadow-md' : plan.color}`}
              >
                {plan.highlight && (
                  <span className="badge-blue mb-3 inline-block">Most popular</span>
                )}
                <h3 className="text-lg font-bold text-gray-900">{plan.label}</h3>
                <p className="text-3xl font-bold text-brand-600 mt-2">{plan.price}<span className="text-sm text-gray-400 font-normal">/month</span></p>
                <p className="text-sm text-gray-500 mt-1">{plan.apps}</p>
                <button
                  className={`w-full mt-4 ${plan.highlight ? 'btn-primary' : 'btn-secondary'}`}
                  onClick={() => window.open('https://career.talentaiq.in/billing', '_blank')}
                >
                  {billing?.plan === plan.key ? 'Current plan' : 'Upgrade'}
                </button>
              </div>
            ))}
          </div>
        </>
      )}
    </AppShell>
  )
}
