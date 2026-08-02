import axios from 'axios'
import { useAuthStore } from '../store/auth'

const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8001'

export const api = axios.create({
  baseURL: `${API_URL}/api/v1`,
  headers: { 'Content-Type': 'application/json' },
})

// Attach JWT on every request
api.interceptors.request.use((config) => {
  const token = useAuthStore.getState().token
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// Handle 401 — clear auth and redirect to login
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      useAuthStore.getState().clearAuth()
      window.location.href = '/login'
    }
    return Promise.reject(error)
  }
)

// ── API methods ───────────────────────────────────────────────────────────────

export const careerApi = {
  // Resume
  uploadResume: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return api.post('/resume/upload', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },
  getProfile: () => api.get('/resume/profile'),

  // Match
  getMatchFeed: (limit = 20, offset = 0) =>
    api.get('/match/feed', { params: { limit, offset } }),
  approveMatch: (matchId: string) =>
    api.post(`/match/${matchId}/approve`),
  skipMatch: (matchId: string) =>
    api.post(`/match/${matchId}/skip`),
  getPreferences: () => api.get('/match/preferences'),

  // Apply
  queueApplication: (jobId: string) =>
    api.post('/apply/queue', null, { params: { job_id: jobId } }),
  getTracker: (status?: string, limit = 20, offset = 0) =>
    api.get('/apply/tracker', { params: { status, limit, offset } }),
  getReceipt: (applicationId: string) =>
    api.get(`/apply/${applicationId}/receipt`),
  pauseAgent: () => api.post('/apply/pause'),
  resumeAgent: () => api.post('/apply/resume-agent'),

  // Account
  getConsentStatus: () => api.get('/account/consent'),
  recordConsent: (purposes: string[], isActive: boolean) =>
    api.post('/account/consent', { purposes, is_active: isActive }),
  getBilling: () => api.get('/account/billing'),
  exportData: () => api.get('/account/export'),
  deleteAccount: () => api.delete('/account/delete'),
}
