import React, { useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { CheckCircle } from 'lucide-react'
import toast from 'react-hot-toast'
import { Spinner } from '../../components/shared/UI'
import { supabase } from '../../lib/supabase'
import { api } from '../../lib/api'
import { useAuthStore } from '../../store/auth'

const CONSENT_PURPOSES = [
  { key: 'resume_storage',      label: 'Resume storage & parsing',           required: true },
  { key: 'job_matching',        label: 'Job matching & scoring',             required: true },
  { key: 'auto_apply',          label: 'Automated job application',          required: true },
  { key: 'whatsapp_alerts',     label: 'WhatsApp match alerts',              required: false },
  { key: 'email_tracking',      label: 'Recruiter email reply tracking',     required: false },
  { key: 'linkedin_import',     label: 'LinkedIn connection import',         required: false },
  { key: 'referral_activation', label: 'Referral network activation',        required: false },
]

export const OnboardingPage: React.FC = () => {
  const navigate = useNavigate()
  const { setAuth } = useAuthStore()
  const [step, setStep] = useState<1 | 2 | 3>(1)
  const [loading, setLoading] = useState(false)
  const [hasSession, setHasSession] = useState(false)
  const [consents, setConsents] = useState<Record<string, boolean>>(
    Object.fromEntries(CONSENT_PURPOSES.map(p => [p.key, p.required]))
  )
  const [form, setForm] = useState({
    first_name: '', last_name: '', email: '', password: '', phone: '', city: '',
  })

  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => {
      if (data.session) {
        setHasSession(true)
        setForm(f => ({ ...f, email: data.session!.user.email || '' }))
      }
    })
  }, [])

  const toggleConsent = (key: string, required: boolean) => {
    if (required) return
    setConsents(prev => ({ ...prev, [key]: !prev[key] }))
  }

  const registerCandidate = async (token: string) => {
    const activeConsents = Object.entries(consents)
      .filter(([, v]) => v)
      .map(([k]) => k)

    const params = new URLSearchParams({
      first_name: form.first_name,
      last_name: form.last_name,
    })
    if (form.phone) params.append('phone', form.phone)
    if (form.city) params.append('city', form.city)
    activeConsents.forEach(p => params.append('consent_purposes', p))

    const res = await api.post(`/account/register?${params.toString()}`, null, {
      headers: { Authorization: `Bearer ${token}` },
    })
    return res.data
  }

  const handleSubmit = async () => {
    setLoading(true)
    try {
      let token: string

      if (hasSession) {
        // Already authenticated (e.g. arrived here from login with no candidate row yet)
        const { data } = await supabase.auth.getSession()
        token = data.session!.access_token
      } else {
        // Brand new signup
        const { data, error } = await supabase.auth.signUp({
          email: form.email,
          password: form.password,
        })
        if (error || !data.session) {
          toast.error(error?.message || 'Could not create account.')
          setLoading(false)
          return
        }
        token = data.session.access_token
      }

      const candidate = await registerCandidate(token)
      setAuth(candidate, token)
      toast.success('Account created! Welcome to TalentAIQ Career.')
      navigate('/dashboard')
    } catch (err: any) {
      const message = err?.response?.data?.detail || 'Something went wrong. Please try again.'
      toast.error(message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-gray-900 via-indigo-950 to-gray-900 flex items-center justify-center p-4">
      <div className="w-full max-w-md">
        <div className="text-center mb-8">
          <div className="inline-flex items-center justify-center w-14 h-14 rounded-2xl bg-brand-600 mb-4">
            <span className="text-white text-2xl font-bold">T</span>
          </div>
          <h1 className="text-2xl font-bold text-white">Create your account</h1>
          <p className="text-sm text-gray-400 mt-1">Set up your AI career agent in 3 steps</p>
        </div>

        <div className="flex items-center justify-center gap-2 mb-6">
          {[1, 2, 3].map(s => (
            <div key={s} className={`w-8 h-8 rounded-full flex items-center justify-center text-sm font-medium ${
              step >= s ? 'bg-brand-600 text-white' : 'bg-gray-200 text-gray-500'
            }`}>
              {step > s ? <CheckCircle size={16} /> : s}
            </div>
          ))}
        </div>

        <div className="card p-6 space-y-4">
          {step === 1 && (
            <>
              <div>
                <label className="label">First name</label>
                <input className="input" value={form.first_name}
                  onChange={e => setForm({ ...form, first_name: e.target.value })} required />
              </div>
              <div>
                <label className="label">Last name</label>
                <input className="input" value={form.last_name}
                  onChange={e => setForm({ ...form, last_name: e.target.value })} required />
              </div>
              {!hasSession && (
                <>
                  <div>
                    <label className="label">Email address</label>
                    <input type="email" className="input" value={form.email}
                      onChange={e => setForm({ ...form, email: e.target.value })} required />
                  </div>
                  <div>
                    <label className="label">Password</label>
                    <input type="password" className="input" value={form.password}
                      onChange={e => setForm({ ...form, password: e.target.value })} required />
                  </div>
                </>
              )}
              <div>
                <label className="label">City</label>
                <input className="input" value={form.city}
                  onChange={e => setForm({ ...form, city: e.target.value })} />
              </div>
              <div>
                <label className="label">Phone (optional)</label>
                <input className="input" value={form.phone}
                  onChange={e => setForm({ ...form, phone: e.target.value })} />
              </div>
              <button className="btn-primary w-full" onClick={() => setStep(2)}
                disabled={!form.first_name || !form.last_name || (!hasSession && (!form.email || !form.password))}>
                Continue
              </button>
            </>
          )}

          {step === 2 && (
            <>
              <p className="text-sm text-gray-600 mb-2">
                Choose what you'd like TalentAIQ Career to do on your behalf (DPDP 2023 compliant).
              </p>
              {CONSENT_PURPOSES.map(p => (
                <label key={p.key} className="flex items-center gap-3 py-1.5">
                  <input
                    type="checkbox"
                    checked={consents[p.key]}
                    disabled={p.required}
                    onChange={() => toggleConsent(p.key, p.required)}
                  />
                  <span className="text-sm text-gray-700">
                    {p.label} {p.required && <span className="text-gray-400">(required)</span>}
                  </span>
                </label>
              ))}
              <div className="flex gap-2 mt-4">
                <button className="btn-secondary flex-1" onClick={() => setStep(1)}>Back</button>
                <button className="btn-primary flex-1" onClick={() => setStep(3)}>Continue</button>
              </div>
            </>
          )}

          {step === 3 && (
            <>
              <p className="text-sm text-gray-600">Review and confirm to finish setup.</p>
              <div className="text-sm text-gray-800 space-y-1 bg-gray-50 rounded-lg p-3">
                <p><strong>Name:</strong> {form.first_name} {form.last_name}</p>
                <p><strong>City:</strong> {form.city || '—'}</p>
                <p><strong>Consents granted:</strong> {Object.entries(consents).filter(([, v]) => v).length}</p>
              </div>
              <div className="flex gap-2 mt-4">
                <button className="btn-secondary flex-1" onClick={() => setStep(2)}>Back</button>
                <button
                  className="btn-primary flex-1 flex items-center justify-center gap-2"
                  onClick={handleSubmit}
                  disabled={loading}
                >
                  {loading && <Spinner size={14} className="text-white" />}
                  Finish setup
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
