import React, { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import { Zap } from 'lucide-react'
import toast from 'react-hot-toast'
import { useAuthStore } from '../../store/auth'
import { Spinner } from '../../components/shared/UI'
import { supabase } from '../../lib/supabase'
import { careerApi } from '../../lib/api'

export const LoginPage: React.FC = () => {
  const navigate = useNavigate()
  const { setAuth } = useAuthStore()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [loading, setLoading] = useState(false)

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault()
    setLoading(true)
    try {
      const { data, error } = await supabase.auth.signInWithPassword({ email, password })

      if (error || !data.session) {
        toast.error(error?.message || 'Login failed. Please check your credentials.')
        setLoading(false)
        return
      }

      const token = data.session.access_token

      // Fetch the candidate profile from our own backend using the real token
      let candidate
      try {
        const res = await careerApi.getProfile()
        candidate = res.data
      } catch {
        // Candidate record doesn't exist yet in our DB — send to onboarding
        setAuth(
          {
            id: '',
            supabase_uid: data.session.user.id,
            first_name: '',
            last_name: '',
            email: data.session.user.email || email,
            plan: 'free',
            is_paused: false,
          },
          token
        )
        toast('Please complete your profile to continue.')
        navigate('/onboarding')
        return
      }

      setAuth(candidate, token)
      navigate('/dashboard')
    } catch (err) {
      toast.error('Login failed. Please try again.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-gray-50 flex items-center justify-center p-4">
      <div className="w-full max-w-sm">
        <div className="text-center mb-8">
          <div className="inline-flex items-center justify-center w-12 h-12 rounded-2xl bg-brand-600 mb-4">
            <Zap size={24} className="text-white" />
          </div>
          <h1 className="text-2xl font-bold text-gray-900">TalentAIQ Career</h1>
          <p className="text-sm text-gray-500 mt-1">Your AI job application agent</p>
        </div>
        <div className="card p-6">
          <form onSubmit={handleLogin} className="space-y-4">
            <div>
              <label className="label">Email address</label>
              <input
                type="email"
                className="input"
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </div>
            <div>
              <label className="label">Password</label>
              <input
                type="password"
                className="input"
                placeholder="••••••••"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>
            <button
              type="submit"
              disabled={loading}
              className="btn-primary w-full flex items-center justify-center gap-2"
            >
              {loading && <Spinner size={14} className="text-white" />}
              Sign in
            </button>
          </form>
          <p className="text-center text-sm text-gray-500 mt-4">
            New here?{' '}
            <Link to="/onboarding" className="text-brand-600 hover:text-brand-700 font-medium">
              Create account
            </Link>
          </p>
        </div>
        <p className="text-center text-xs text-gray-400 mt-6">
          By signing in you agree to our{' '}
          <a href="https://career.talentaiq.in/privacy" className="underline">Privacy Policy</a>
          {' '}(DPDP 2023 compliant)
        </p>
      </div>
    </div>
  )
}
